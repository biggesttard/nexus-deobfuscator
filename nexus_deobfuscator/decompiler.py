"""Decompiler: stages 5-7 of the deobfuscation pipeline.

Turns VM stack code into readable Lua/Luau source.

Pipeline per prototype:

1. ``flow.FlowGraph`` builds basic blocks along encoded ``next_pc`` edges, folds
   literal-condition junk branches, and finds dominators and natural loops.
2. Static scope analysis maps the VM's ``depth * 2^31 + slot`` cell keys onto
   named Lua locals (scope chains are verified to be consistent at every join).
3. Symbolic stack execution folds pushes/pops into expressions, recognising
   compiler idioms: method calls, multiple assignment, table constructors,
   ``and``/``or`` value chains and compound conditions.
4. Regions are structured into ``if``/``while``/``repeat``/``for`` statements
   using post-dominators and the loop forest. Child prototypes are emitted
   inline as real closures so upvalues become ordinary lexical references.
5. Clean-up passes merge declarations, recover numeric ``for`` loops, and a
   final lexical-visibility check rejects any output whose variables would not
   resolve exactly as the VM resolves them.

Anything that cannot be represented exactly raises ``StructureError``; callers
fall back to the low-level translation instead of emitting guessed source.
"""

from dataclasses import dataclass

from .flow import EXIT, FlowGraph, StructureError
from .tree import (
    Assign, Bin, Break, Call, CallStmt, Closure, Continue, Edge, First,
    ForIn, ForNum, ForValues, Function, Global, GlobalTarget, If, Index, IndexTarget,
    IterState, KEYWORDS, Lit, LocalDecl, Pack, PackItem, Printer, Ref, Repeat, Return,
    ScopeDecl, Table, Un, Var, VarRef, VarTarget, Vararg, While, is_identifier, iter_stmts,
    negate, simplify_not, stmt_vars, stmt_vars_ordered, target_read, terminates,
)
from .handlers import bind_handlers, call_modes

_DEPTH = 2147483648
_BINARY = {
    'ADD': '+', 'SUB': '-', 'MUL': '*', 'DIV': '/', 'FLOOR_DIV': '//', 'MOD': '%', 'POW': '^',
    'CONCAT': '..', 'EQ': '==', 'NE': '~=', 'LT': '<', 'LE': '<=', 'GT': '>', 'GE': '>=',
    'AND': 'and', 'OR': 'or',
}
_STORE_OPS = {'STORE_LOCAL', 'MARK_LOCAL', 'SET_NAME', 'STORE_NAME'}
_VIRTUAL_EXIT = object()


class _Abort(Exception):
    """Expression-mode speculation failed; caller restores state."""


class Scope:
    def __init__(self, key):
        self.key = key
        self.vars = {}

    def __repr__(self):
        return f'Scope({self.key})'


@dataclass
class _Ctx:
    loop: object = None


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _trivial(expr):
    """Values that may be evaluated later without changing behaviour."""
    if expr.bound is not None:
        return True
    if isinstance(expr, (Lit, Closure, Vararg, IterState, ForValues)):
        return True
    if isinstance(expr, VarRef) and expr.var.kind == 'temp':
        return True
    if isinstance(expr, First) and isinstance(expr.inner, Vararg):
        return True
    return False


def _cheap(expr):
    """Values that may be duplicated textually."""
    return _trivial(expr) or isinstance(expr, (VarRef, Global))


def _pure(expr):
    """No side effects; safe to drop when the VM discards it."""
    if expr.bound is not None or isinstance(expr, (Lit, VarRef, Closure, Vararg, Global)):
        return True
    if isinstance(expr, First):
        return isinstance(expr.inner, Vararg)
    if isinstance(expr, Un) and expr.op == 'not':
        return _pure(expr.operand)
    if isinstance(expr, Bin):
        if expr.op in {'and', 'or'}:
            return _pure(expr.left) and _pure(expr.right)
        return isinstance(expr.left, Lit) and isinstance(expr.right, Lit) and expr.op in {
            '==', '~=', '+', '-', '*'}
    if isinstance(expr, Table):
        return all(_pure(item) for item in expr.children())
    if isinstance(expr, (Pack, IterState)):
        return all(_pure(item) for item in expr.children())
    return False


def _test(cond, when):
    if when == 'true':
        return cond
    if when == 'false':
        return negate(cond)
    if when == 'nil':
        return Bin('==', cond, Lit(None))
    if when == 'not-nil':
        return Bin('~=', cond, Lit(None))
    raise StructureError(f'unknown branch polarity {when!r}')


class ProgramEmitter:
    def __init__(self, root, wrapper):
        self.root = root
        self.wrapper = wrapper
        self.modes = call_modes(wrapper)
        self.method_opcodes = set(self.modes['method'])
        self.multret_opcodes = set(self.modes['multret'])
        self.functions = []
        self.temp_counter = 0
        self.globals = set()

    def new_temp(self, name=None):
        self.temp_counter += 1
        var = Var(('temp', self.temp_counter), 'temp')
        if name:
            var.name = name
        return var

    def emit_function(self, prototype, parent_chain):
        emitter = FunctionEmitter(self, prototype, parent_chain)
        function = emitter.run()
        self.functions.append(function)
        return function


class FunctionEmitter:
    def __init__(self, program, prototype, parent_chain):
        self.program = program
        self.proto = prototype
        self.parent_chain = list(parent_chain)
        self.graph = FlowGraph(prototype)
        self.emitted = set()
        self.expr_mode = 0
        self.vararg = False
        self.child_cache = {}
        self.ipdom_cache = {}
        self.journal = []
        self.root_scope = Scope((prototype.identifier, 'root'))
        self.enter_scopes = {}
        self._scope_chains()
        self.params = []
        for parameter in prototype.parameters:
            try:
                slot = int(parameter.decode('ascii') if isinstance(parameter, bytes) else parameter)
            except (TypeError, ValueError, UnicodeDecodeError):
                raise StructureError(f'{prototype.identifier}: non-numeric parameter key {parameter!r}')
            var = Var((prototype.identifier, 'param', slot), 'param', self.root_scope)
            self.root_scope.vars[slot] = var
            self.params.append(var)

    # ------------------------------------------------------------------
    # Scope analysis
    def _scope_chains(self):
        graph = self.graph
        chains = {self.graph.start: (self.root_scope,)}
        pending = [self.graph.start]
        while pending:
            pc = pending.pop()
            chain = chains[pc]
            item = graph.by_pc[pc]
            if item.operation == 'SCOPE_ENTER':
                scope = self.enter_scopes.setdefault(pc, Scope((self.proto.identifier, pc)))
                after = chain + (scope,)
            elif item.operation == 'SCOPE_LEAVE':
                if len(chain) <= 1:
                    raise StructureError(f'{self.proto.identifier} PC {pc}: scope underflow')
                after = chain[:-1]
            else:
                after = chain
            for target in graph.successors(pc):
                if target == EXIT:
                    continue
                if target in chains:
                    if chains[target] != after:
                        raise StructureError(
                            f'{self.proto.identifier} PC {target}: inconsistent lexical scopes')
                else:
                    chains[target] = after
                    pending.append(target)
        self.chains = chains

    def full_chain(self, pc):
        return self.parent_chain + list(self.chains[pc])

    def resolve(self, key, pc):
        if not isinstance(key, int) or isinstance(key, bool):
            raise StructureError(f'{self.proto.identifier} PC {pc}: unsupported scope key {key!r}')
        depth, slot = divmod(key, _DEPTH)
        chain = self.full_chain(pc)
        position = len(chain) - 1 - depth
        if position < 0:
            raise StructureError(f'{self.proto.identifier} PC {pc}: scope depth {depth} escapes')
        scope = chain[position]
        var = scope.vars.get(slot)
        if var is None:
            var = Var((scope.key, slot), 'local', scope)
            scope.vars[slot] = var
        return var

    def store_target(self, key, pc):
        if not isinstance(key, int) or isinstance(key, bool):
            raise StructureError(f'{self.proto.identifier} PC {pc}: unsupported local key {key!r}')
        scope = self.chains[pc][-1]
        var = scope.vars.get(key)
        if var is None:
            var = Var((scope.key, key), 'local', scope)
            scope.vars[key] = var
        return var

    def name_target(self, key, pc):
        if isinstance(key, bytes):
            self.program.globals.add(key)
            return GlobalTarget(key)
        return VarTarget(self.resolve(key, pc))

    def name_read(self, key, pc):
        if isinstance(key, bytes):
            self.program.globals.add(key)
            return Global(key)
        return VarRef(self.resolve(key, pc))

    # ------------------------------------------------------------------
    # Statement emission helpers
    def emit(self, out, stmt):
        if self.expr_mode:
            raise _Abort()
        out.append(stmt)

    def bind(self, expr, out, name=None, stack=None):
        if self.expr_mode:
            raise _Abort()
        if expr.bound is not None:
            return
        if stack:
            # Values that are also live elsewhere must be materialized before their users.
            for node in list(expr.walk())[1:]:
                if (node.bound is None and not _trivial(node) and not isinstance(node, Pack)
                        and not node.multi and any(entry is node for entry in stack)):
                    self.bind(node, out, stack=stack)
        if expr.multi:
            raise StructureError(f'{self.proto.identifier}: cannot bind a multi-value expression')
        if isinstance(expr, Pack):
            for item in expr.items:
                if not _trivial(item):
                    self.bind(item, out)
            return
        var = self.program.new_temp(name)
        declaration = LocalDecl([VarTarget(var)], [expr])
        declaration.defining = True
        out.append(declaration)
        expr.bound = var
        if isinstance(expr, Table):
            expr.open = False

    def flush(self, stack, out):
        for value in stack:
            if _trivial(value):
                continue
            if isinstance(value, Pack):
                if value.group:
                    raise StructureError(f'{self.proto.identifier}: statement inside a multiple assignment')
                for item in value.items:
                    if not _trivial(item):
                        if item.multi:
                            raise StructureError(f'{self.proto.identifier}: pending multi-value tuple')
                        self.bind(item, out)
                continue
            if isinstance(value, Ref):
                for item in value.children():
                    if not _trivial(item):
                        self.bind(item, out)
                continue
            if value.multi:
                raise StructureError(f'{self.proto.identifier}: pending multi-value call')
            self.bind(value, out, stack=stack)

    def share(self, exprs, out):
        """Materialize non-cheap sub-expressions referenced more than once."""
        counts, order = {}, []

        def visit(expr):
            if expr is None:
                return
            if expr.bound is not None:
                return
            key = id(expr)
            if key in counts:
                counts[key][1] += 1
                return
            counts[key] = [expr, 1]
            for child in expr.children():
                visit(child)
            order.append(expr)          # post-order: operands before their users

        for expr in exprs:
            visit(expr)
        for expr in order:
            entry = counts[id(expr)]
            if entry[1] > 1 and not _cheap(expr) and not isinstance(expr, Pack):
                self.bind(expr, out)

    def statement(self, out, stack, stmt):
        if self.expr_mode:
            raise _Abort()
        self.flush(stack, out)
        self.share(list(stmt.exprs()), out)
        out.append(stmt)

    # ------------------------------------------------------------------
    # Packs and tuples
    def make_pack(self, items):
        items = list(items)
        if items and isinstance(items[-1], Pack) and not isinstance(items[-1], ForValues):
            tail = items.pop()
            if tail.group:
                raise StructureError(f'{self.proto.identifier}: tuple consumed during assignment')
            items.extend(tail.items)
        for item in items[:-1]:
            if item.multi or isinstance(item, Pack):
                raise StructureError(f'{self.proto.identifier}: tuple value in non-tail position')
        return Pack(items)

    def as_pack(self, value):
        if isinstance(value, Pack):
            return value
        if value.multi:
            return Pack([value])
        raise StructureError(f'{self.proto.identifier}: expected a tuple, found {type(value).__name__}')

    def finish_group(self, pack, out, stack):
        targets = pack.group
        if isinstance(pack, ForValues):
            if not targets:
                pack.loop.forin_vars = []
                return
            if any(not isinstance(stmt, ScopeDecl) for stmt in out) or out is not pack.loop.body_out:
                raise StructureError(f'{self.proto.identifier}: generic-for variables bound late')
            indexes = sorted(targets)
            if indexes != list(range(1, len(indexes) + 1)):
                raise StructureError(f'{self.proto.identifier}: sparse generic-for variables')
            variables = []
            for index in indexes:
                target = targets[index]
                if not isinstance(target, VarTarget) or target.var.kind != 'local':
                    raise StructureError(f'{self.proto.identifier}: generic-for target is not a local')
                variables.append(target.var)
            if len(set(variables)) != len(variables):
                raise StructureError(f'{self.proto.identifier}: repeated generic-for variable')
            for var in variables:
                var.for_declared = True
            pack.loop.forin_vars = variables
            pack.group = {}
            return
        if not targets:
            impure = [item for item in pack.items if not _pure(item)]
            for item in impure:
                if isinstance(item, Call):
                    item.multi = item.multi
                    self.statement(out, stack, CallStmt(item))
                else:
                    self.statement(out, stack, LocalDecl([VarTarget(self.program.new_temp('_'))], [item]))
            return
        indexes = sorted(targets)
        if indexes != list(range(1, len(indexes) + 1)):
            raise StructureError(f'{self.proto.identifier}: sparse multiple assignment')
        pack.group = {}
        self.statement(out, stack, Assign([targets[index] for index in indexes], list(pack.items)))

    # ------------------------------------------------------------------
    # Symbolic execution of one block
    def constant(self, instruction):
        constants = self.proto.constants
        if not 0 <= instruction.operand < len(constants):
            raise StructureError(
                f'{self.proto.identifier} PC {instruction.pc}: constant index {instruction.operand} invalid')
        return constants[instruction.operand]

    def exec_block(self, block, stack, out):
        """Execute a block symbolically. Returns (stack, condition) for branches."""
        items = block.instructions
        limit = len(items) - (1 if block.kind in {'cond', 'iter'} else 0)
        index = 0
        while index < limit:
            instruction = items[index]
            if instruction.operation in _STORE_OPS:
                run = [instruction]
                while (index + len(run) < limit and items[index + len(run)].operation in _STORE_OPS):
                    run.append(items[index + len(run)])
                consumed = self.exec_store_run(run, stack, out)
                index += consumed
                continue
            self.exec_one(instruction, stack, out)
            index += 1
        if block.kind == 'cond':
            if not stack:
                raise StructureError(f'{self.proto.identifier}: branch on empty stack')
            cond = stack.pop()
            self.mark_used(cond)
            return cond
        return None

    def pop(self, stack, instruction, use=True):
        if not stack:
            raise StructureError(f'{self.proto.identifier} PC {instruction.pc}: stack underflow')
        value = stack.pop()
        if use:
            self.mark_used(value)
        return value

    def take(self, stack, count):
        if count > len(stack):
            raise StructureError(f'{self.proto.identifier}: stack underflow')
        values = stack[len(stack) - count:] if count else []
        del stack[len(stack) - count:]
        for value in values:
            self.mark_used(value)
        return values

    def mark_used(self, value):
        if not getattr(value, 'used', False):
            if self.expr_mode:
                self.journal.append((value, 'used', False))
            value.used = True

    def bump_created(self, pack):
        if self.expr_mode:
            self.journal.append((pack, 'created', pack.created))
        pack.created += 1

    @staticmethod
    def in_stack(value, stack):
        for entry in stack:
            if entry is value:
                return True
            for node in entry.walk():
                if node is value:
                    return True
        return False

    def exec_store_run(self, run, stack, out):
        """STORE/SET instructions; consecutive stores become one assignment."""
        first = run[0]
        top = stack[-1] if stack else None
        if isinstance(top, PackItem) or len(run) == 1:
            self.exec_store(first, self.pop(stack, first), stack, out)
            return 1
        if len(run) > len(stack):
            run = run[:len(stack)]
        values = stack[-len(run):]
        if any(isinstance(value, (PackItem, Pack)) or value.multi for value in values):
            self.exec_store(first, self.pop(stack, first), stack, out)
            return 1
        values = self.take(stack, len(run))
        targets = [self.store_destination(item) for item in run]
        targets.reverse()
        self.statement(out, stack, Assign(targets, values))
        return len(run)

    def store_destination(self, instruction):
        key = self.constant(instruction)
        if instruction.operation in {'STORE_LOCAL', 'MARK_LOCAL'}:
            return VarTarget(self.store_target(key, instruction.pc))
        return self.name_target(key, instruction.pc)

    def exec_store(self, instruction, value, stack, out):
        target = self.store_destination(instruction)
        if isinstance(value, PackItem) and isinstance(value.pack, Pack) and value.pack.bound is None \
                and any(entry is value.pack for entry in stack):
            if self.expr_mode:
                raise _Abort()
            if value.index in value.pack.group:
                raise StructureError(f'{self.proto.identifier}: tuple element assigned twice')
            value.pack.group[value.index] = target
            return
        if isinstance(value, (Pack, Ref)) or value.multi:
            raise StructureError(f'{self.proto.identifier} PC {instruction.pc}: tuple stored to a name')
        self.statement(out, stack, Assign([target], [value]))

    def exec_one(self, instruction, stack, out):
        op = instruction.operation
        pc = instruction.pc
        push = stack.append

        def pop():
            return self.pop(stack, instruction)

        if op in {'JUMP', 'SCOPE_LEAVE', 'MARK_CAPTURED'}:
            return
        if op == 'CONDITIONAL_JUMP':
            cond = pop()          # folded literal branch
            if not _pure(cond):
                self.statement(out, stack, LocalDecl([VarTarget(self.program.new_temp('_'))], [cond]))
            return
        if op == 'HANDLER_GUARD':
            raise StructureError(f'{self.proto.identifier} PC {pc}: guard handler executed')
        if op == 'PUSH_NIL':
            push(Lit(None))
        elif op == 'PUSH_TRUE':
            push(Lit(True))
        elif op == 'PUSH_FALSE':
            push(Lit(False))
        elif op in {'LOAD_CONSTANT', 'PUSH_LITERAL'}:
            push(Lit(self.constant(instruction)))
        elif op == 'LOAD_NAME':
            push(self.name_read(self.constant(instruction), pc))
        elif op in {'CLOSURE', 'LOAD_CHILD_CLOSURE'}:
            children = self.proto.children
            if not 0 <= instruction.operand < len(children):
                raise StructureError(f'{self.proto.identifier} PC {pc}: child index invalid')
            child = children[instruction.operand]
            function = self.child_cache.get(child.identifier)
            if function is None:
                function = self.program.emit_function(child, self.full_chain(pc))
                self.child_cache[child.identifier] = function
            push(Closure(function))
        elif op == 'LOAD_VARARGS':
            self.vararg = True
            push(Vararg())
        elif op == 'LOAD_VARARG':
            self.vararg = True
            push(First(Vararg()))
        elif op == 'NEW_TABLE':
            push(Table())
        elif op == 'POP':
            value = self.pop(stack, instruction, use=False)
            if self.in_stack(value, stack):
                pass                      # discarding a duplicate reference
            elif isinstance(value, Pack):
                if value.created != len(value.group) and not isinstance(value, ForValues):
                    raise StructureError(f'{self.proto.identifier} PC {pc}: tuple element used as a value')
                self.finish_group(value, out, stack)
            elif getattr(value, 'used', False):
                pass                      # already evaluated by another consumer
            elif _pure(value) or isinstance(value, IterState):
                pass
            elif isinstance(value, Call):
                self.statement(out, stack, CallStmt(value))
            elif isinstance(value, Ref):
                pass
            else:
                self.statement(out, stack, LocalDecl([VarTarget(self.program.new_temp('_'))], [value]))
        elif op == 'STACK_PEEK':
            if not stack:
                raise StructureError(f'{self.proto.identifier} PC {pc}: peek on empty stack')
            push(stack[-1])
        elif op == 'SWAP':
            first, second = pop(), pop()
            nested = (any(node is second for node in first.walk())
                      or any(node is first for node in second.walk()))
            if not nested and not _pure(first) and not _pure(second):
                stack.extend((second, first))
                self.bind(second, out)
                self.bind(first, out)
                stack.pop()
                stack.pop()
            push(first)
            push(second)
        elif op == 'PACK_STACK_RANGE':
            count = instruction.operand
            if count > len(stack):
                raise StructureError(f'{self.proto.identifier} PC {pc}: tuple underflow')
            push(self.make_pack(self.take(stack, count)))
        elif op == 'UNWRAP_TUPLE':
            value = pop()
            if isinstance(value, Pack) and value.bound is None:
                if value.group:
                    raise StructureError(f'{self.proto.identifier}: tuple unwrapped during assignment')
                if not value.items:
                    push(Lit(None))
                else:
                    if any(not _pure(item) for item in value.items[1:]):
                        raise StructureError(f'{self.proto.identifier}: discarded tuple values have effects')
                    head = value.items[0]
                    push(First(head) if head.multi else head)
            elif value.multi:
                push(First(value))
            else:
                push(value)
        elif op == 'TABLE_GET':
            mode = instruction.operand_mode
            if mode == 'stack-key':
                key = pop()
            elif mode == 'constant-key':
                key = Lit(self.constant(instruction))
            elif mode == 'immediate-key':
                key = Lit(instruction.operand)
            else:
                raise StructureError(f'{self.proto.identifier} PC {pc}: unknown TABLE_GET mode {mode}')
            table = pop()
            if mode == 'immediate-key' and (isinstance(table, Pack) or table.multi):
                pack = self.as_pack(table) if not isinstance(table, Pack) else table
                if pack is not table:
                    for position, entry in enumerate(stack):
                        if entry is table:
                            stack[position] = pack
                self.bump_created(pack)
                push(PackItem(pack, instruction.operand))
            elif isinstance(table, (Pack, Ref)) or table.multi:
                raise StructureError(f'{self.proto.identifier} PC {pc}: indexing a tuple')
            else:
                push(Index(table, key))
        elif op == 'TABLE_SET':
            value, key, table = pop(), pop(), pop()
            if (isinstance(table, Table) and table.open and table.bound is None
                    and any(entry is table for entry in stack) and not self._multi_tail(table)
                    and not self.expr_mode):
                table.fields.append(('key', key, value))
            else:
                self.check_value(value, pc)
                self.statement(out, stack, Assign([IndexTarget(table, key)], [value]))
        elif op == 'TABLE_SET_RANGE':
            values, first, table = pop(), pop(), pop()
            pack = self.as_pack(values) if (isinstance(values, Pack) or values.multi) else Pack([values])
            position = sum(1 for field in table.fields if field[0] == 'pos') + 1 \
                if isinstance(table, Table) else None
            if (isinstance(table, Table) and table.open and table.bound is None
                    and any(entry is table for entry in stack) and not self._multi_tail(table)
                    and isinstance(first, Lit) and first.value == position and not self.expr_mode
                    and all(field[0] == 'pos' for field in table.fields)):
                for item in pack.items:
                    table.fields.append(('pos', item))
            else:
                if pack.items and pack.items[-1].multi:
                    raise StructureError(f'{self.proto.identifier} PC {pc}: open-ended range store')
                if not isinstance(first, Lit) or not _is_number(first.value):
                    raise StructureError(f'{self.proto.identifier} PC {pc}: dynamic range store')
                targets = [IndexTarget(table, Lit(first.value + offset))
                           for offset in range(len(pack.items))]
                if targets:
                    self.statement(out, stack, Assign(targets, list(pack.items)))
        elif op == 'SCOPE_ENTER':
            scope = self.enter_scopes[pc]
            self.emit(out, ScopeDecl(scope))
        elif op == 'GLOBAL_REFERENCE':
            push(Ref(self.name_target(self.constant(instruction), pc)))
        elif op == 'TABLE_REFERENCE':
            key, table = pop(), pop()
            push(Ref(IndexTarget(table, key)))
        elif op == 'LOAD_REFERENCE':
            reference = pop()
            if not isinstance(reference, Ref):
                raise StructureError(f'{self.proto.identifier} PC {pc}: LOAD_REFERENCE without reference')
            push(target_read(reference.target))
        elif op == 'ASSIGN_REFERENCES':
            values = pop()
            pack = self.as_pack(values) if (isinstance(values, Pack) or values.multi) else Pack([values])
            count = instruction.operand
            if count > len(stack):
                raise StructureError(f'{self.proto.identifier} PC {pc}: reference underflow')
            references = self.take(stack, count)
            if any(not isinstance(reference, Ref) for reference in references):
                raise StructureError(f'{self.proto.identifier} PC {pc}: assignment target missing')
            if not pack.items:
                pack = Pack([Lit(None)])
            self.statement(out, stack, Assign([reference.target for reference in references],
                                              list(pack.items)))
        elif op == 'ITERATOR_STATE':
            values = pop()
            pack = self.as_pack(values) if (isinstance(values, Pack) or values.multi) else Pack([values])
            push(IterState(pack))
        elif op == 'CALL':
            arguments = pop()
            arguments = self.as_pack(arguments) if not isinstance(arguments, Pack) else arguments
            if arguments.group:
                raise StructureError(f'{self.proto.identifier} PC {pc}: arguments during assignment')
            method = instruction.opcode in self.program.method_opcodes
            self_value = pop() if method else None
            function = pop()
            multi = instruction.opcode in self.program.multret_opcodes
            self.check_value(function, pc)
            if method:
                self.check_value(self_value, pc)
                key = function.key if isinstance(function, Index) else None
                if (isinstance(function, Index) and function.bound is None and function.obj is self_value
                        and isinstance(key, Lit) and key.bound is None and isinstance(key.value, bytes)
                        and is_identifier(key.value.decode('latin-1'))):
                    push(Call(function, arguments.items, multi, self_value,
                              key.value.decode('latin-1')))
                else:
                    push(Call(function, [self_value] + arguments.items, multi))
            else:
                push(Call(function, arguments.items, multi))
        elif op in {'NEGATE', 'NOT', 'LENGTH'}:
            value = pop()
            self.check_value(value, pc)
            if op == 'NEGATE':
                if isinstance(value, Lit) and _is_number(value.value) and value.bound is None:
                    push(Lit(-value.value))
                else:
                    push(Un('-', value))
            elif op == 'NOT':
                if isinstance(value, Lit) and value.bound is None:
                    push(Lit(value.value is None or value.value is False))
                else:
                    push(Un('not', value))
            else:
                push(Un('#', value))
        elif op in _BINARY or (op.endswith('_CONST') and op[:-6] in _BINARY):
            base = op[:-6] if op.endswith('_CONST') else op
            operator = _BINARY[base]
            if op.endswith('_CONST'):
                literal, value = Lit(self.constant(instruction)), pop()
                if instruction.operand_mode == 'stack-constant-left':
                    left, right = literal, value
                else:
                    left, right = value, literal
            else:
                right, left = pop(), pop()
            self.check_value(left, pc)
            self.check_value(right, pc)
            push(self.binary(operator, left, right, stack, out))
        elif op in {'RETURN_RANGE', 'RETURN_EMPTY'}:
            count = instruction.operand if op == 'RETURN_RANGE' else 0
            if count > len(stack):
                raise StructureError(f'{self.proto.identifier} PC {pc}: return underflow')
            pack = self.make_pack(self.take(stack, count))
            self.statement(out, stack, Return(pack.items))
        else:
            raise StructureError(f'{self.proto.identifier} PC {pc}: unsupported operation {op!r}')

    def check_value(self, value, pc):
        if isinstance(value, (Pack, Ref, IterState)) or (value.multi and not isinstance(value, Call)):
            raise StructureError(f'{self.proto.identifier} PC {pc}: tuple used as a value')
        if isinstance(value, Call) and value.multi:
            raise StructureError(f'{self.proto.identifier} PC {pc}: multi-result call used as a value')

    @staticmethod
    def _multi_tail(table):
        return bool(table.fields) and table.fields[-1][0] == 'pos' and table.fields[-1][1].multi

    def binary(self, operator, left, right, stack, out):
        if (isinstance(left, Lit) and isinstance(right, Lit) and left.bound is None and right.bound is None
                and isinstance(left.value, int) and isinstance(right.value, int)
                and not isinstance(left.value, bool) and not isinstance(right.value, bool)
                and operator in {'+', '-', '*'}):
            value = {'+': left.value + right.value, '-': left.value - right.value,
                     '*': left.value * right.value}[operator]
            if -2 ** 53 < value < 2 ** 53:
                return Lit(value)
        if operator in {'and', 'or'} and not _pure(right):
            # The VM evaluated both operands eagerly.
            stack.extend((left, right))
            self.bind(left, out)
            self.bind(right, out)
            stack.pop()
            stack.pop()
        return Bin(operator, left, right)

    # ------------------------------------------------------------------
    # Structuring
    def context_nodes(self, loop):
        graph = self.graph
        nodes = {node for node in graph.blocks if graph.loop_of.get(node) is loop}
        nodes |= {header for header, inner in graph.loops.items() if inner.parent is loop}
        return nodes

    def context_successors(self, loop, node, nodes):
        graph = self.graph
        if node in graph.loops and graph.loops[node] is not loop:
            follow = graph.loops[node].follow
            raw = [follow] if follow is not None else []
        else:
            raw = graph.succ(node)
        return [target for target in raw
                if target != EXIT and target in nodes
                and not (loop is not None and target == loop.header)]

    def common_successor(self, loop, left, right, outer_stop):
        """Earliest block reached from both branches, ignoring abrupt exits."""
        nodes = self.context_nodes(loop)

        def reach(start):
            seen, pending = set(), [start]
            while pending:
                node = pending.pop()
                if node in seen or node not in nodes or node == outer_stop:
                    if node == outer_stop:
                        seen.add(node)
                    continue
                seen.add(node)
                pending.extend(self.context_successors(loop, node, nodes))
            return seen

        common = reach(left) & reach(right)
        if not common:
            return _VIRTUAL_EXIT
        return min(common, key=lambda node: self.graph.rpo_index.get(node, 1 << 30))

    def ipdom(self, loop, node):
        key = loop.header if loop is not None else None
        if key not in self.ipdom_cache:
            self.ipdom_cache[key] = self._postdominators(loop)
        return self.ipdom_cache[key].get(node, _VIRTUAL_EXIT)

    def _postdominators(self, loop):
        graph = self.graph
        nodes = self.context_nodes(loop)
        successors = {}
        for node in nodes:
            if node in graph.loops and graph.loops[node] is not loop:
                follow = graph.loops[node].follow
                raw = [follow] if follow is not None else []
            else:
                raw = graph.succ(node)
            mapped = []
            for target in raw:
                if (target == EXIT or target not in nodes
                        or (loop is not None and target == loop.header)):
                    mapped.append(_VIRTUAL_EXIT)
                else:
                    mapped.append(target)
            successors[node] = mapped or [_VIRTUAL_EXIT]
        everything = set(nodes) | {_VIRTUAL_EXIT}
        postdom = {node: set(everything) for node in nodes}
        postdom[_VIRTUAL_EXIT] = {_VIRTUAL_EXIT}
        changed = True
        while changed:
            changed = False
            for node in nodes:
                common = set.intersection(*(postdom[target] for target in successors[node]))
                updated = common | {node}
                if updated != postdom[node]:
                    postdom[node] = updated
                    changed = True
        result = {}
        for node in nodes:
            strict = postdom[node] - {node}
            # The immediate post-dominator is the strict post-dominator post-dominated by all others.
            best = None
            for candidate in strict:
                if all(other in postdom[candidate] for other in strict):
                    best = candidate
                    break
            result[node] = best if best is not None else _VIRTUAL_EXIT
        return result

    def path(self, node, stop, ctx, stack, out=None, entering=False):
        out = [] if out is None else out
        current = node
        graph = self.graph
        while True:
            if current == stop:
                return out, stack
            loop = ctx.loop
            if current == EXIT:
                self.emit(out, Return([]))
                return out, None
            if loop is not None and current == loop.header and not entering:
                self.emit(out, self.edge('continue', stack, loop, out))
                return out, None
            if loop is not None and current == loop.follow:
                self.emit(out, self.edge('break', stack, loop, out))
                return out, None
            inner = graph.loops.get(current)
            if inner is not None and not (entering and inner is loop):
                if self.expr_mode:
                    raise _Abort()
                if inner.parent is not loop:
                    raise StructureError(f'{self.proto.identifier}: loop entered from outside its parent')
                follow, stack = self.emit_loop(inner, stack, ctx, out)
                if follow is None:
                    return out, None
                current = follow
                continue
            entering = False
            if graph.loop_of.get(current) is not loop:
                raise StructureError(f'{self.proto.identifier}: unstructured edge to block {current}')
            if current in self.emitted:
                raise StructureError(f'{self.proto.identifier}: block {current} reached twice')
            self.emitted.add(current)
            block = graph.blocks[current]
            if block.kind == 'iter':
                raise StructureError(f'{self.proto.identifier}: iterator outside its loop header')
            cond = self.exec_block(block, stack, out)
            if block.kind == 'return':
                return out, None
            if block.kind == 'goto':
                current = block.targets[0]
                continue
            result = self.branch(current, block, cond, stack, ctx, out, stop)
            if result is None:
                return out, None
            current, stack = result

    def edge(self, kind, stack, loop, out):
        if self.expr_mode:
            raise _Abort()
        edge = Edge(kind, list(stack), loop)
        loop.edges.append((edge, out))
        return edge

    def speculate(self, function):
        """Run ``function`` in expression mode, restoring state on failure."""
        saved = set(self.emitted)
        mark = len(self.journal)
        self.expr_mode += 1
        try:
            result = function()
        except (_Abort, StructureError):
            self.emitted = saved
            while len(self.journal) > mark:
                obj, attribute, previous = self.journal.pop()
                setattr(obj, attribute, previous)
            return None
        finally:
            self.expr_mode -= 1
        if not self.expr_mode:
            del self.journal[mark:]
        return result

    def branch(self, node, block, cond, stack, ctx, out, outer_stop=None):
        taken, fall = block.targets
        when = block.terminator.branch_when
        probe, probe_when = cond, when
        while stack and probe_when in {'true', 'false'}:
            if stack[-1] is probe:
                result = self.value_short_circuit(node, probe, probe_when, taken, fall, stack, ctx)
                if result is not None:
                    return result
                break
            if not (isinstance(probe, Un) and probe.op == 'not' and probe.bound is None):
                break
            probe = probe.operand
            probe_when = 'false' if probe_when == 'true' else 'true'
        if self.expr_mode:
            raise _Abort()
        # Bind pending values first so the test never re-evaluates a shared operand.
        self.flush(stack, out)
        test = _test(cond, when)
        test, taken, fall, merged = self.merge_conditions(node, test, taken, fall, stack, ctx)
        join = self.ipdom(ctx.loop, node)
        if join is _VIRTUAL_EXIT:
            join = self.common_successor(ctx.loop, taken, fall, outer_stop)
        self.share([test], out)
        stop = outer_stop if join is _VIRTUAL_EXIT else join
        then_out, then_stack = self.path(taken, stop, ctx, list(stack))
        else_out, else_stack = self.path(fall, stop, ctx, list(stack))
        if stop is None:
            out.append(If(test, then_out, else_out))
            return None
        join = stop
        branches = [(then_out, then_stack), (else_out, else_stack)]
        reached = [(body, values) for body, values in branches if values is not None]
        if not reached:
            out.append(If(test, then_out, else_out))
            return None
        merged_stack, declarations = self.merge_stacks(reached)
        out.extend(declarations)
        out.append(If(test, then_out, else_out))
        return join, merged_stack

    def merge_stacks(self, branches):
        heights = {len(values) for _, values in branches}
        if len(heights) != 1:
            raise StructureError(f'{self.proto.identifier}: stack heights differ at a join')
        height = heights.pop()
        result, temps = [], []
        assignments = [([], []) for _ in branches]
        for position in range(height):
            values = [values[position] for _, values in branches]
            if all(value is values[0] for value in values):
                result.append(values[0])
                continue
            temp = self.program.new_temp()
            temps.append(temp)
            result.append(VarRef(temp))
            for index, value in enumerate(values):
                assignments[index][0].append(VarTarget(temp))
                assignments[index][1].append(value)
        for (body, _), (targets, values) in zip(branches, assignments):
            if targets:
                for value in values:
                    if isinstance(value, (Pack, Ref, IterState)) or value.multi:
                        raise StructureError(f'{self.proto.identifier}: tuple merged at a join')
                self.share(values, body)
                body.append(Assign(targets, values))
        declarations = [LocalDecl([VarTarget(temp) for temp in temps])] if temps else []
        return result, declarations

    def value_short_circuit(self, node, cond, when, taken, fall, stack, ctx):
        graph = self.graph
        for target in (taken, fall):
            if target == EXIT or target in graph.loops or target in self.emitted:
                return None
            if graph.loop_of.get(target) is not ctx.loop:
                return None
        join = self.common_successor(ctx.loop, taken, fall, None)
        if join is _VIRTUAL_EXIT or join in graph.loops:
            return None
        base = list(stack)

        def attempt():
            if taken != join:
                _, kept = self.path(taken, join, ctx, list(base))
                if kept is None or len(kept) != len(base) or any(
                        left is not right for left, right in zip(kept, base)):
                    raise _Abort()
            _, final = self.path(fall, join, ctx, list(base))
            if final is None or len(final) != len(base):
                raise _Abort()
            if any(left is not right for left, right in zip(final[:-1], base[:-1])):
                raise _Abort()
            rhs = final[-1]
            if isinstance(rhs, (Pack, Ref, IterState)) or rhs.multi:
                raise _Abort()
            return rhs

        rhs = self.speculate(attempt)
        if rhs is None:
            return None
        operator = 'and' if when == 'false' else 'or'
        return join, base[:-1] + [Bin(operator, cond, rhs)]

    def merge_conditions(self, node, test, taken, fall, stack, ctx):
        graph = self.graph
        merged = [node]
        changed = True
        while changed:
            changed = False
            for side in ('fall', 'taken'):
                candidate = fall if side == 'fall' else taken
                other = taken if side == 'fall' else fall
                if candidate == EXIT or candidate in graph.loops or candidate in self.emitted:
                    continue
                if graph.loop_of.get(candidate) is not ctx.loop:
                    continue
                block = graph.blocks[candidate]
                if block.kind != 'cond' or any(pred not in merged for pred in block.preds):
                    continue
                base = list(stack)

                def attempt(block=block, base=base):
                    trial = list(base)
                    self.emitted.add(block.start)
                    cond = self.exec_block(block, trial, [])
                    if len(trial) != len(base) or any(a is not b for a, b in zip(trial, base)):
                        raise _Abort()
                    return cond

                outcome = self.speculate(lambda attempt=attempt, block=block, side=side,
                                         other=other, test=test: self._combine(
                                             attempt(), block, side, other, test))
                if outcome is None:
                    continue
                combined, taken, fall = outcome
                test = combined
                merged.append(block.start)
                changed = True
                break
        return test, taken, fall, merged

    @staticmethod
    def _combine(cond2, block, side, other, test):
        test2 = _test(cond2, block.terminator.branch_when)
        taken2, fall2 = block.targets
        if side == 'fall':
            if taken2 == other:
                return Bin('or', test, test2), other, fall2
            if fall2 == other:
                return Bin('or', test, negate(test2)), other, taken2
        else:
            if fall2 == other:
                return Bin('and', test, test2), taken2, other
            if taken2 == other:
                return Bin('and', test, negate(test2)), fall2, other
        raise _Abort()

    def emit_loop(self, loop, stack, ctx, out):
        graph = self.graph
        loop.edges = []
        header = graph.blocks[loop.header]
        body_ctx = _Ctx(loop)
        if header.kind == 'iter':
            if len(header.instructions) != 1:
                raise StructureError(f'{self.proto.identifier}: generic-for header has extra code')
            if not stack or not isinstance(stack[-1], IterState):
                raise StructureError(f'{self.proto.identifier}: generic-for without iterator state')
            exhausted, body_start = header.targets
            if exhausted != loop.follow:
                raise StructureError(f'{self.proto.identifier}: generic-for exit is not the loop follow')
            self.flush(stack[:-1], out)
            state = stack[-1]
            self.emitted.add(loop.header)
            values = ForValues(loop)
            loop.forin_vars = None
            loop.body_out = []
            body, _ = self.path(body_start, None, body_ctx, list(stack) + [values], out=loop.body_out)
            if loop.forin_vars is None:
                raise StructureError(f'{self.proto.identifier}: generic-for values never consumed')
            for edge, _ in loop.edges:
                if len(edge.stack) != len(stack) or any(a is not b for a, b in zip(edge.stack, stack)):
                    raise StructureError(f'{self.proto.identifier}: generic-for stack changed')
            self._strip_trailing_continue(body)
            statement = ForIn(loop.forin_vars, list(state.pack.items), body)
            statement.loop = loop
            out.append(statement)
            return loop.follow, list(stack)

        self.flush(stack, out)
        temps = []
        header_stack = []
        for value in stack:
            if isinstance(value, (Pack, Ref, IterState)) or value.multi:
                raise StructureError(f'{self.proto.identifier}: tuple live across a loop header')
            temp = self.program.new_temp()
            temps.append(temp)
            header_stack.append(VarRef(temp))
        if temps:
            out.append(LocalDecl([VarTarget(temp) for temp in temps], list(stack)))
        body, _ = self.path(loop.header, None, body_ctx, list(header_stack), entering=True)
        breaks = []
        for edge, location in loop.edges:
            if edge.kind == 'continue':
                targets, values = [], []
                for temp, current, value in zip(temps, header_stack, edge.stack):
                    if value is not current:
                        targets.append(VarTarget(temp))
                        values.append(value)
                if len(edge.stack) != len(header_stack):
                    raise StructureError(f'{self.proto.identifier}: stack height changes around a loop')
                if targets:
                    self._edge_assign(edge, location, targets, values)
            else:
                breaks.append((edge, location))
        follow_stack = None
        declarations = []
        if breaks:
            heights = {len(edge.stack) for edge, _ in breaks}
            if len(heights) != 1:
                raise StructureError(f'{self.proto.identifier}: stack heights differ after a loop')
            height = heights.pop()
            follow_stack = []
            follow_temps = []
            for position in range(height):
                values = [edge.stack[position] for edge, _ in breaks]
                if all(value is values[0] for value in values):
                    follow_stack.append(values[0])
                else:
                    temp = self.program.new_temp()
                    follow_temps.append(temp)
                    follow_stack.append(VarRef(temp))
                    for (edge, location), value in zip(breaks, values):
                        self._edge_assign(edge, location, [VarTarget(temp)], [value], append=True)
            if follow_temps:
                declarations.append(LocalDecl([VarTarget(temp) for temp in follow_temps]))
        elif loop.follow is not None:
            raise StructureError(f'{self.proto.identifier}: loop follow is never reached')
        self._strip_trailing_continue(body)
        out.extend(declarations)
        statement = While(None, body)
        statement.loop = loop
        out.append(statement)
        if loop.follow is None:
            return None, None
        return loop.follow, follow_stack

    def _edge_assign(self, edge, location, targets, values, append=False):
        for value in values:
            if isinstance(value, (Pack, Ref, IterState)) or value.multi:
                raise StructureError(f'{self.proto.identifier}: tuple carried on a loop edge')
        prefix = []
        self.share(values, prefix)
        if prefix:
            index = next(position for position, item in enumerate(location) if item is edge)
            location[index:index] = prefix
        if append and edge.assign is not None:
            edge.assign.targets.extend(targets)
            edge.assign.values.extend(values)
        else:
            edge.assign = Assign(targets, values)

    @staticmethod
    def _strip_trailing_continue(body):
        if body and isinstance(body[-1], Edge) and body[-1].kind == 'continue':
            body[-1].kind = 'fall'

    def run(self):
        entry_out = []
        if self.root_scope.vars or True:
            entry_out.append(ScopeDecl(self.root_scope))
        body, _ = self.path(self.graph.start, None, _Ctx(None), [], out=entry_out)
        function = Function(self.params, self.vararg, body, self.proto.identifier)
        function.root_scope = self.root_scope
        return function


# ----------------------------------------------------------------------
# Clean-up passes


def _all_functions(function):
    yield function
    for stmt in iter_stmts(function.body):
        for expr in _stmt_top_exprs(stmt):
            for node in expr.walk():
                if isinstance(node, Closure):
                    yield from _all_functions(node.function)


def _stmt_top_exprs(stmt):
    exprs = list(stmt.exprs())
    if isinstance(stmt, LocalDecl) and getattr(stmt, 'defining', False):
        exprs = [child for value in stmt.values for child in value.children()]
        exprs += [value for value in stmt.values if isinstance(value, Closure)]
    if isinstance(stmt, Edge) and stmt.assign is not None:
        exprs = list(stmt.assign.exprs())
    return exprs


def _simplify_blocks(stmts):
    """Recursively simplify control flow inside a statement list."""
    result = []
    for stmt in stmts:
        for block in stmt.blocks():
            block[:] = _simplify_blocks(block)
        if isinstance(stmt, Edge) and stmt.kind == 'fall':
            if stmt.assign is not None:
                result.append(stmt.assign)
            continue
        if isinstance(stmt, If):
            if not stmt.then and not stmt.orelse:
                if _pure(stmt.cond):
                    continue
            if not stmt.then and stmt.orelse:
                stmt.cond, stmt.then, stmt.orelse = negate(stmt.cond), stmt.orelse, []
            if stmt.orelse and terminates(stmt.then) and terminates(stmt.orelse) \
                    and _size(stmt.then) > _size(stmt.orelse) \
                    and not (len(stmt.orelse) == 1 and isinstance(stmt.orelse[0], If)):
                stmt.cond, stmt.then, stmt.orelse = negate(stmt.cond), stmt.orelse, stmt.then
            if stmt.orelse and terminates(stmt.then):
                tail = stmt.orelse
                stmt.orelse = []
                result.append(stmt)
                result.extend(_simplify_blocks(tail))
                continue
            if stmt.orelse and terminates(stmt.orelse) and not terminates(stmt.then) \
                    and not (len(stmt.orelse) == 1 and isinstance(stmt.orelse[0], If)):
                tail = stmt.then
                stmt.cond, stmt.then, stmt.orelse = negate(stmt.cond), stmt.orelse, []
                result.append(stmt)
                result.extend(_simplify_blocks(tail))
                continue
        result.append(stmt)
    return result


def _size(stmts):
    return sum(1 for _ in iter_stmts(stmts))


def _is_plain_break(stmt):
    return (isinstance(stmt, Edge) and stmt.kind == 'break' and stmt.assign is None) \
        or isinstance(stmt, Break)


def _has_continue(stmts):
    for stmt in stmts:
        if isinstance(stmt, Edge) and stmt.kind == 'continue':
            return True
        if isinstance(stmt, Continue):
            return True
        if isinstance(stmt, (While, Repeat, ForIn, ForNum)):
            continue
        for block in stmt.blocks():
            if _has_continue(block):
                return True
    return False


def _loop_forms(stmts):
    for stmt in stmts:
        for block in stmt.blocks():
            _loop_forms(block)
    for index, stmt in enumerate(stmts):
        if not isinstance(stmt, While) or stmt.cond is not None:
            continue
        body = stmt.body
        if body and isinstance(body[0], If) and not body[0].orelse and len(body[0].then) == 1 \
                and _is_plain_break(body[0].then[0]):
            stmt.cond = negate(body[0].cond)
            del body[0]
            continue
        if body and isinstance(body[-1], If) and not body[-1].orelse and len(body[-1].then) == 1 \
                and _is_plain_break(body[-1].then[0]) and not _has_continue(body[:-1]):
            repeat = Repeat(body[:-1], body[-1].cond)
            repeat.loop = getattr(stmt, 'loop', None)
            stmts[index] = repeat


def _eval_guard(stmts, env):
    """Evaluate a numeric-for guard tree; True means the loop body runs."""
    for stmt in stmts:
        if _is_plain_break(stmt):
            return False
        if isinstance(stmt, If):
            branch = stmt.then if _eval_expr(stmt.cond, env) else stmt.orelse
            if not _eval_guard(branch, env):
                return False
            continue
        raise ValueError('not a guard')
    return True


def _eval_expr(expr, env):
    if expr.bound is not None:
        raise ValueError('bound')
    if isinstance(expr, Lit):
        return expr.value
    if isinstance(expr, VarRef):
        if expr.var not in env:
            raise ValueError('foreign variable')
        return env[expr.var]
    if isinstance(expr, Un) and expr.op == 'not':
        value = _eval_expr(expr.operand, env)
        return value is None or value is False
    if isinstance(expr, Un) and expr.op == '-':
        return -_eval_expr(expr.operand, env)
    if isinstance(expr, Bin):
        if expr.op == 'and':
            left = _eval_expr(expr.left, env)
            return _eval_expr(expr.right, env) if left not in (None, False) else left
        if expr.op == 'or':
            left = _eval_expr(expr.left, env)
            return left if left not in (None, False) else _eval_expr(expr.right, env)
        left, right = _eval_expr(expr.left, env), _eval_expr(expr.right, env)
        if not all(_is_number(value) for value in (left, right)):
            raise ValueError('non-number')
        return {'<': left < right, '<=': left <= right, '>': left > right, '>=': left >= right,
                '==': left == right, '~=': left != right}[expr.op]
    raise ValueError('unsupported guard expression')


def _assigned_vars(stmts):
    result = set()
    for stmt in iter_stmts(stmts):
        if isinstance(stmt, Assign):
            for target in stmt.targets:
                if isinstance(target, VarTarget):
                    result.add(target.var)
        if isinstance(stmt, Edge) and stmt.assign is not None:
            for target in stmt.assign.targets:
                if isinstance(target, VarTarget):
                    result.add(target.var)
    return result


def _closure_vars(stmts):
    result = set()
    for stmt in iter_stmts(stmts):
        for expr in _stmt_top_exprs(stmt):
            for node in expr.walk():
                if isinstance(node, Closure):
                    for inner in node.function.body:
                        result |= stmt_vars(inner)
    return result


def _numeric_for(stmts):
    for stmt in stmts:
        for block in stmt.blocks():
            _numeric_for(block)
    index = 0
    while index < len(stmts):
        loop = stmts[index]
        if not (isinstance(loop, While) and loop.cond is None and index > 0):
            index += 1
            continue
        init = stmts[index - 1]
        replacement = _match_numeric_for(init, loop)
        if replacement is None:
            index += 1
            continue
        stmts[index - 1:index + 1] = [replacement]
    return stmts


def _match_numeric_for(init, loop):
    if not isinstance(init, Assign) or len(init.targets) != 3:
        return None
    if not all(isinstance(target, VarTarget) and target.var.kind == 'local' for target in init.targets):
        return None
    counter, limit, step = (target.var for target in init.targets)
    if len({counter, limit, step}) != 3:
        return None
    body = list(loop.body)
    while body and isinstance(body[-1], Edge) and body[-1].kind == 'fall' and body[-1].assign is None:
        body.pop()
    if len(body) < 2 or not isinstance(body[0], If):
        return None
    increment = body[-1]
    if not (isinstance(increment, Assign) and len(increment.targets) == 1
            and isinstance(increment.targets[0], VarTarget) and increment.targets[0].var is counter
            and isinstance(increment.values[0], Bin) and increment.values[0].op == '+'
            and isinstance(increment.values[0].left, VarRef) and increment.values[0].left.var is counter
            and isinstance(increment.values[0].right, VarRef) and increment.values[0].right.var is step):
        return None
    guard, inner = body[0], body[1:-1]
    try:
        for step_value in (1, 2, -1, -2):
            for current in (0, 1, 2):
                for bound in (0, 1, 2):
                    expected = current <= bound if step_value > 0 else current >= bound
                    actual = _eval_guard([guard], {counter: current, limit: bound, step: step_value})
                    if actual != expected:
                        return None
    except (ValueError, TypeError, KeyError):
        return None
    if _has_continue(inner):
        return None
    used = set()
    for stmt in inner:
        used |= stmt_vars(stmt)
    if limit in used or step in used:
        return None
    if counter in _assigned_vars(inner) or counter in _closure_vars(inner):
        return None
    for value in init.values:
        for node in value.walk():
            if isinstance(node, VarRef) and node.var in (counter, limit, step):
                return None
    for var in (counter, limit, step):
        var.for_declared = True
    start, finish, increment_value = init.values
    if isinstance(increment_value, Lit) and increment_value.value == 1 \
            and not isinstance(increment_value.value, bool):
        increment_value = None
    statement = ForNum(counter, start, finish, increment_value, inner)
    statement.loop = getattr(loop, 'loop', None)
    return statement


def _declaration_source(stmt):
    if isinstance(stmt, ScopeDecl):
        return set(stmt.declared())
    if (isinstance(stmt, LocalDecl) and not stmt.values and not getattr(stmt, 'defining', False)
            and all(isinstance(target, VarTarget) for target in stmt.targets)):
        return {target.var for target in stmt.targets}
    return None


def _undeclare(decl, variables):
    if isinstance(decl, ScopeDecl):
        for var in variables:
            var.merged = True
    else:
        decl.targets = [target for target in decl.targets if target.var not in variables]


def _expr_vars(exprs):
    """Variables used by expressions, including inside the closures they contain.

    ``local c = signal:Connect(function() c:Disconnect() end)`` would not see ``c``,
    so such a declaration must stay separate from its assignment.
    """
    return stmt_vars(Return(list(exprs)))


def _merge_from(stmts, index, pending, decl):
    position = index + 1
    while pending and position < len(stmts):
        stmt = stmts[position]
        touched = stmt_vars(stmt) & pending
        if not touched:
            position += 1
            continue
        if (isinstance(stmt, Assign)
                and all(isinstance(target, VarTarget) and target.var in pending
                        for target in stmt.targets)
                and len({target.var for target in stmt.targets}) == len(stmt.targets)):
            targets = {target.var for target in stmt.targets}
            closure = (len(stmt.targets) == 1 and len(stmt.values) == 1
                       and isinstance(stmt.values[0], Closure) and stmt.values[0].bound is None)
            if closure or not (_expr_vars(stmt.values) & targets):
                _undeclare(decl, targets)
                stmts[position] = LocalDecl(list(stmt.targets), list(stmt.values), function_form=closure)
                pending -= targets
                touched -= targets
        if touched and isinstance(stmt, If):
            later = set()
            for after in stmts[position + 1:]:
                later |= stmt_vars(after)
            in_cond = _expr_vars([stmt.cond])
            then_vars = set().union(*(stmt_vars(item) for item in stmt.then)) if stmt.then else set()
            else_vars = set().union(*(stmt_vars(item) for item in stmt.orelse)) if stmt.orelse else set()
            for branch, mine, other in ((stmt.then, then_vars, else_vars),
                                        (stmt.orelse, else_vars, then_vars)):
                sink = {var for var in touched
                        if var in mine and var not in other and var not in in_cond and var not in later}
                if sink:
                    ordered = [var for var in _ordered(decl) if var in sink]
                    _undeclare(decl, sink)
                    branch.insert(0, LocalDecl([VarTarget(var) for var in ordered]))
                    pending -= sink
                    touched -= sink
        pending -= touched
        position += 1


def _ordered(decl):
    if isinstance(decl, ScopeDecl):
        return list(decl.scope.vars.values())
    return [target.var for target in decl.targets]


def _merge_declarations(stmts):
    index = 0
    while index < len(stmts):
        pending = _declaration_source(stmts[index])
        if pending:
            _merge_from(stmts, index, pending, stmts[index])
        index += 1
    stmts[:] = [stmt for stmt in stmts
                if not (isinstance(stmt, LocalDecl) and not stmt.targets)]
    _function_declarations(stmts)
    for stmt in stmts:
        for block in stmt.blocks():
            _merge_declarations(block)
        for expr in _stmt_top_exprs(stmt):
            for node in expr.walk():
                if isinstance(node, Closure):
                    _merge_declarations(node.function.body)


def _function_declarations(stmts):
    """``local f = nil; f = function`` / ``local f; f = function`` -> ``local function f``."""
    index = 0
    while index + 1 < len(stmts):
        first, second = stmts[index], stmts[index + 1]
        if (isinstance(first, LocalDecl) and len(first.targets) == 1
                and isinstance(first.targets[0], VarTarget)
                and (not first.values or (len(first.values) == 1 and isinstance(first.values[0], Lit)
                                          and first.values[0].value is None
                                          and first.values[0].bound is None))
                and not getattr(first, 'defining', False)
                and isinstance(second, Assign) and len(second.targets) == 1
                and isinstance(second.targets[0], VarTarget)
                and second.targets[0].var is first.targets[0].var
                and len(second.values) == 1 and isinstance(second.values[0], Closure)
                and second.values[0].bound is None):
            stmts[index:index + 2] = [LocalDecl(list(second.targets), list(second.values),
                                                function_form=True)]
        index += 1


def _is_continue(stmt):
    return isinstance(stmt, Continue) or isinstance(stmt, Edge) and stmt.kind == 'continue'


def _drop_continue(block):
    """Remove a trailing continue; keep any stack-merge assignment it carries."""
    last = block[-1]
    if isinstance(last, Edge):
        last.kind = 'fall'
        if last.assign is None:
            block.pop()
    else:
        block.pop()


def _continue_tail(stmts, movable):
    """Rewrite a statement list in tail position of a loop body without continue.

    A continue at the end of the body is a no-op; ``if c then ...; continue end; rest``
    becomes ``if c then ... else rest end``.
    """
    out = list(stmts)
    if out and _is_continue(out[-1]):
        _drop_continue(out)
    for index, stmt in enumerate(out):
        if not isinstance(stmt, If):
            continue
        rest = out[index + 1:]
        then_c = bool(stmt.then) and _is_continue(stmt.then[-1])
        else_c = bool(stmt.orelse) and _is_continue(stmt.orelse[-1])
        if not rest:
            stmt.then[:] = _continue_tail(stmt.then, movable)
            stmt.orelse[:] = _continue_tail(stmt.orelse, movable)
            break
        if movable and then_c != else_c:
            other = stmt.orelse if then_c else stmt.then
            if other and terminates(other):
                continue
            other.extend(rest)
            del out[index + 1:]
            stmt.then[:] = _continue_tail(stmt.then, movable)
            stmt.orelse[:] = _continue_tail(stmt.orelse, movable)
            break
    return out


def _eliminate_continues(function):
    for stmt in iter_stmts(function.body):
        if isinstance(stmt, (While, ForIn, ForNum)):
            stmt.body[:] = _continue_tail(stmt.body, True)
        elif isinstance(stmt, Repeat):
            # The until-condition sees the body's locals, so only drop trailing continues.
            stmt.body[:] = _continue_tail(stmt.body, False)


def _assign_labels(stmts, counter):
    for stmt in stmts:
        if isinstance(stmt, (While, Repeat, ForIn, ForNum)) and _has_continue(stmt.body):
            counter[0] += 1
            stmt.label = f'continue_{counter[0]}'
            loop = getattr(stmt, 'loop', None)
            if loop is not None:
                loop.label = stmt.label
        for block in stmt.blocks():
            _assign_labels(block, counter)
        for expr in _stmt_top_exprs(stmt):
            for node in expr.walk():
                if isinstance(node, Closure):
                    _assign_labels(node.function.body, counter)


def _strip_final_return(function):
    body = function.body
    if body and isinstance(body[-1], Return) and not body[-1].values:
        body.pop()


# ----------------------------------------------------------------------
# Naming and validation

_BUILTINS = {
    'select', 'table', 'math', 'string', 'getfenv', 'setfenv', '_ENV', '_G', 'type', 'typeof',
    'pairs', 'ipairs', 'next', 'unpack', 'print', 'error', 'pcall', 'tostring', 'tonumber',
}


def _hint_from(value):
    if value is None:
        return None
    if isinstance(value, VarRef) and 'i' in value.var.hints:
        return 'position'
    if isinstance(value, First):
        return _hint_from(value.inner)
    if isinstance(value, Bin) and value.op in ('and', 'or'):
        return _hint_from(value.right) if value.op == 'and' else _hint_from(value.left)
    if isinstance(value, Call):
        if isinstance(value.func, VarRef) and 'random' in value.func.var.hints and len(value.args) == 1:
            return 'randomIndex'
        if value.method in ('connect', 'Connect', 'Once'):
            return 'connection'
        if _callee(value) == b'getgenv':
            return 'environment'
        if _callee(value) == b'rawget' and len(value.args) == 2:
            return _literal_string(value.args[1])
        if isinstance(value.func, VarRef) and 'shuffleCopy' in value.func.var.hints:
            return 'shuffledItems'
        if isinstance(value.func, Index) and _literal_string(value.func.key) == 'new' and isinstance(value.func.obj, Global):
            if value.func.obj.name != b'Instance' and isinstance(value.func.obj.name, bytes):
                kind = value.func.obj.name.decode('latin-1')
                return kind[:1].lower() + kind[1:]
        if value.method in ('GetService', 'FindService'):
            if value.args and not isinstance(value.args[0], Lit):
                return 'service'
        if value.method in {'GetService', 'FindService', 'WaitForChild', 'FindFirstChild',
                            'FindFirstChildOfClass', 'FindFirstChildWhichIsA'} and value.args:
            argument = value.args[0]
            if isinstance(argument, Lit) and isinstance(argument.value, bytes):
                return argument.value.decode('latin-1')
        if isinstance(value.func, Index) and isinstance(value.func.key, Lit) \
                and value.func.key.value == b'new' and value.args:
            argument = value.args[0]
            if isinstance(argument, Lit) and isinstance(argument.value, bytes):
                text = argument.value.decode('latin-1')
                return text[:1].lower() + text[1:]
    if isinstance(value, Index) and isinstance(value.key, Lit) and isinstance(value.key.value, bytes):
        text = value.key.value.decode('latin-1')
        if is_identifier(text):
            return text
    return None


def _find_global_aliases(functions):
    """Locals that only ever hold an unmodified global (``local type = type``).

    Such a local can safely take the global's own name: both always hold the same value,
    so shadowing the global cannot change any read.
    """
    writes, assigned_globals, candidates = {}, set(), {}
    for function in functions:
        for stmt in iter_stmts(function.body):
            if isinstance(stmt, ForIn):
                for var in stmt.targets:
                    writes[var] = writes.get(var, 0) + 2
            if isinstance(stmt, ForNum):
                writes[stmt.var] = writes.get(stmt.var, 0) + 2
            if not isinstance(stmt, (Assign, LocalDecl)):
                continue
            values = list(stmt.values)
            for position, target in enumerate(stmt.targets):
                if isinstance(target, GlobalTarget):
                    assigned_globals.add(target.name)
                elif isinstance(target, VarTarget):
                    writes[target.var] = writes.get(target.var, 0) + 1
                    value = values[position] if position < len(values) else None
                    # Only a declaration qualifies: before a later plain assignment the
                    # local would still be nil where the global is not.
                    if isinstance(stmt, LocalDecl) and isinstance(value, Global) \
                            and value.bound is None and isinstance(value.name, bytes):
                        candidates[target.var] = value.name
    for var, name in candidates.items():
        text = name.decode('latin-1')
        if writes.get(var) == 1 and name not in assigned_globals and var.kind == 'local' \
                and is_identifier(text):
            var.alias = text


def _callee(call):
    if isinstance(call.func, Global):
        return call.func.name
    if isinstance(call.func, VarRef) and call.func.var.alias:
        return call.func.var.alias.encode('latin-1')


def _literal_string(expr):
    if isinstance(expr, Lit) and isinstance(expr.value, bytes):
        return expr.value.decode('latin-1')


def _function_hints(closure, var):
    """Recognize common function shapes without relying on VM identifiers."""
    function = closure.function
    params = function.params
    body = [s for s in function.body if not isinstance(s, ScopeDecl)]
    if not body:
        return
    last = body[-1]
    if len(body) == 1 and isinstance(last, If) and len(params) == 2 and not last.orelse:
        cond = simplify_not(last.cond, True)
        if (isinstance(cond, Un) and cond.op == 'not' and isinstance(cond.operand, VarRef)
                and cond.operand.var is params[0] and any(isinstance(s, CallStmt) for s in last.then)):
            var.hints.append('checkCondition')
            params[0].hints.append('condition')
            params[1].hints.append('code')
    if (isinstance(last, While) and last.cond is None and len(params) == 1
            and any(isinstance(s, If) and any(isinstance(t, Return) for t in s.then) for s in body)):
        var.hints.append('handleFailure')
        params[0].hints.append('failureCode')
    if isinstance(last, Return) and len(last.values) == 1:
        result = last.values[0]
        if isinstance(result, Bin) and result.op == '..':
            var.hints.append('formatMessage')
            if len(params) == 1:
                params[0].hints.append('text')
        if isinstance(result, VarRef) and len(params) == 1:
            for loop in body:
                if isinstance(loop, ForNum) and any(
                    isinstance(s, Assign) and len(s.targets) == 2 and
                    all(isinstance(t, IndexTarget) and isinstance(t.obj, VarRef)
                        and t.obj.var is result.var for t in s.targets)
                    for s in loop.body
                ):
                    var.hints.append('shuffleCopy')
                    params[0].hints.append('items')
                    result.var.hints.append('shuffled')


def _context_hints(functions):
    """Infer names from uses, including protected calls and object properties."""
    widgets = {}
    for function in functions:
        for stmt in iter_stmts(function.body):
            _usage_hints(stmt)
            if not isinstance(stmt, (Assign, LocalDecl)) or not stmt.values:
                continue
            target, value = stmt.targets[0], stmt.values[0]
            if isinstance(target, IndexTarget) and isinstance(target.obj, VarRef):
                owner = target.obj.var
                if (_literal_string(target.key) in ('velocity', 'Velocity') and isinstance(value, Bin)
                        and value.op == '*' and isinstance(value.right, VarRef)):
                    value.right.var.hints.append('speed')
                if isinstance(value, Closure):
                    owner.hints.append('methods')
                label = _literal_string(value)
                if owner in widgets and _literal_string(target.key) == 'Name' and label and is_identifier(label):
                    owner.hints.insert(0, label[:1].lower() + label[1:] + widgets[owner])
                continue
            if not isinstance(target, VarTarget):
                continue
            var = target.var
            if isinstance(value, Closure):
                _function_hints(value, var)
            if isinstance(value, Call):
                if _callee(value) in (b'pcall', b'xpcall'):
                    var.hints.append('success')
                    if len(stmt.targets) > 1 and isinstance(stmt.targets[1], VarTarget):
                        result = 'result'
                        if value.args and isinstance(value.args[0], Closure):
                            body = value.args[0].function.body
                            if body and isinstance(body[-1], Return) and body[-1].values:
                                result = _hint_from(body[-1].values[0]) or result
                        stmt.targets[1].var.hints.append(result)
                if isinstance(value.func, Index) and _literal_string(value.func.key) == 'new':
                    kind = _literal_string(value.args[0]) if value.args else None
                    if kind in ('TextButton', 'ImageButton', 'TextLabel', 'ScreenGui', 'Frame'):
                        widgets[var] = {'TextButton': 'Button', 'ImageButton': 'Button',
                                        'TextLabel': 'Label', 'ScreenGui': 'Gui'}.get(kind, kind)
            if isinstance(value, Table) and len(value.fields) == 4 and {
                    _literal_string(field[1]) for field in value.fields if field[0] == 'key'
            } == {'f', 'b', 'l', 'r'}:
                copied = all(isinstance(field[-1], Index) for field in value.fields)
                var.hints.insert(0 if copied else len(var.hints), 'previousDirections' if copied else 'directions')
            if isinstance(value, Table) and value.fields and all(
                    isinstance(field[-1], Table) for field in value.fields):
                var.hints.append('rows')
            if isinstance(value, Index) and isinstance(value.obj, VarRef) and isinstance(value.key, VarRef):
                var.hints.append('item')
            if isinstance(value, Bin) and value.op == '+' and isinstance(value.left, VarRef) \
                    and value.left.var is var and isinstance(value.right, Lit) and value.right.value == 1:
                var.hints.append('count')
            if isinstance(value, Bin) and value.op == '%' and any(
                    isinstance(n, VarRef) and n.var is var for n in value.left.walk()):
                var.hints.append('state')


def _usage_hints(stmt):
    # A direct clamp reveals the role of the upper bound.
    if isinstance(stmt, If) and not stmt.orelse:
        cond = simplify_not(stmt.cond, True)
        if (isinstance(cond, Bin) and cond.op == '>' and isinstance(cond.left, VarRef)
                and isinstance(cond.right, VarRef)):
            for step in stmt.then:
                if (isinstance(step, Assign) and len(step.targets) == len(step.values) == 1
                        and isinstance(step.targets[0], VarTarget) and step.targets[0].var is cond.left.var
                        and isinstance(step.values[0], VarRef) and step.values[0].var is cond.right.var):
                    cond.right.var.hints.append('upperLimit')
    for expr in stmt.exprs():
        for node in expr.walk():
            if isinstance(node, Bin) and node.op == '==' and isinstance(node.right, VarRef):
                if isinstance(node.left, Call) and _callee(node.left) in (b'type', b'typeof'):
                    node.right.var.hints.append('expectedType')
            if not isinstance(node, Call):
                continue
            if node.method in ('GetService', 'FindService') and node.args and isinstance(node.args[0], VarRef):
                node.args[0].var.hints.append('serviceName')
            if isinstance(node.func, Index) and isinstance(node.func.key, VarRef):
                node.func.key.var.hints.append('methodName')
                if (len(node.args) == 2 and isinstance(node.args[1], VarRef)
                        and isinstance(node.args[0], VarRef) and isinstance(node.func.obj, VarRef)
                        and node.args[0].var is node.func.obj.var):
                    node.args[1].var.hints.append('argument')


def _collect_hints(functions):
    _context_hints(functions)
    for function in functions:
        for stmt in iter_stmts(function.body):
            if isinstance(stmt, (Assign, LocalDecl)):
                values = list(stmt.values)
                for position, target in enumerate(stmt.targets):
                    var = target.var if isinstance(target, VarTarget) else None
                    if var is None or position >= len(values):
                        continue
                    hint = _hint_from(values[position])
                    if hint:
                        var.hints.append(hint)
            if isinstance(stmt, ForIn):
                iterator = stmt.values[0] if stmt.values else None
                names = None
                if isinstance(iterator, Call):
                    func = iterator.func
                    called = func.name if isinstance(func, Global) else (
                        func.var.alias.encode('latin-1')
                        if isinstance(func, VarRef) and func.var.alias else None)
                    if called == b'ipairs':
                        names = ['index', 'item']
                    elif called == b'pairs':
                        names = ['key', 'value']
                if names is None:
                    names = ['key', 'value']
                for var, name in zip(stmt.targets, names):
                    var.hints.append(name)
            if isinstance(stmt, ForNum):
                stmt.var.hints.append('i')


def _all_vars(functions):
    seen, ordered = set(), []

    def add(var):
        if var is not None and id(var) not in seen:
            seen.add(id(var))
            ordered.append(var)

    for function in functions:
        for var in function.params:
            add(var)
        for stmt in iter_stmts(function.body):
            if isinstance(stmt, ScopeDecl):
                for var in stmt.scope.vars.values():
                    add(var)
            for var in stmt_vars_ordered(stmt):
                add(var)
    return ordered


def assign_names(functions, globals_used):
    reserved = set(KEYWORDS) | set(_BUILTINS)
    reserved |= {name.decode('latin-1') for name in globals_used if isinstance(name, bytes)}
    used = set(reserved)
    _find_global_aliases(functions)
    _collect_hints(functions)
    counters = {}

    def unique(base):
        if base not in used:
            used.add(base)
            return base
        number = counters.get(base, 1)
        while True:
            number += 1
            candidate = f'{base}{number}'
            if candidate not in used:
                counters[base] = number
                used.add(candidate)
                return candidate

    aliased = set()
    for var in _all_vars(functions):
        if var.alias and not var.name and var.alias not in aliased:
            aliased.add(var.alias)
            var.name = var.alias
    for var in _all_vars(functions):
        if var.name == '_' or var.alias in aliased and var.name == var.alias:
            continue
        if var.name:
            var.name = unique(var.name)
            continue
        hint = next((hint for hint in var.hints if is_identifier(hint) and len(hint) <= 32), None)
        if var.kind == 'param':
            var.name = unique(hint or 'arg')
        elif var.kind == 'temp':
            var.name = unique(hint or 't')
        else:
            var.name = unique(hint or 'v')
    for function in functions:
        for param in function.params:
            if param.name == '_':
                param.name = unique('arg')


class _Visibility:
    def __init__(self):
        self.errors = []

    def function(self, function, visible):
        scope = set(visible) | set(function.params)
        self.block(function.body, scope)

    def block(self, stmts, visible):
        visible = set(visible)
        for stmt in stmts:
            self.statement(stmt, visible)

    def expr(self, expr, visible, defining=False):
        nodes = expr.children() if defining else [expr]
        for root in nodes:
            if root is None:
                continue
            for node in root.walk():
                if node.bound is not None and node.bound not in visible:
                    self.errors.append(node.bound)
                if node.bound is not None:
                    continue
                if isinstance(node, VarRef) and node.var not in visible:
                    self.errors.append(node.var)
                if isinstance(node, Closure):
                    self.function(node.function, visible)

    def target(self, target, visible):
        if isinstance(target, VarTarget) and target.var not in visible:
            self.errors.append(target.var)
        for child in target.children():
            self.expr(child, visible)

    def statement(self, stmt, visible):
        if isinstance(stmt, ScopeDecl):
            visible.update(stmt.declared())
        elif isinstance(stmt, LocalDecl):
            defining = getattr(stmt, 'defining', False)
            if stmt.function_form:
                visible.update(target.var for target in stmt.targets)
            for value in stmt.values:
                self.expr(value, visible, defining)
            visible.update(target.var for target in stmt.targets)
        elif isinstance(stmt, Assign):
            for value in stmt.values:
                self.expr(value, visible)
            for target in stmt.targets:
                self.target(target, visible)
        elif isinstance(stmt, Edge):
            if stmt.assign is not None:
                self.statement(stmt.assign, visible)
        elif isinstance(stmt, ForIn):
            for value in stmt.values:
                self.expr(value, visible)
            self.block(stmt.body, visible | set(stmt.targets))
        elif isinstance(stmt, ForNum):
            for value in stmt.exprs():
                self.expr(value, visible)
            self.block(stmt.body, visible | {stmt.var})
        elif isinstance(stmt, Repeat):
            inner = set(visible)
            for child in stmt.body:
                self.statement(child, inner)
            self.expr(stmt.cond, inner)
        else:
            for value in stmt.exprs():
                self.expr(value, visible)
            for block in stmt.blocks():
                self.block(block, visible)


# ----------------------------------------------------------------------
# Entry point


def decompile_program(root, wrapper, *, dialect='luau'):
    """Return structured source for a validated prototype tree or raise StructureError."""
    if dialect not in {'luau', 'lua'}:
        raise ValueError(f'unknown dialect {dialect!r}')
    missing = bind_handlers(root, wrapper)
    if missing:
        raise StructureError(f'missing handler selectors {missing}')
    program = ProgramEmitter(root, wrapper)
    main = program.emit_function(root, [])
    functions = list(_all_functions(main))
    for function in functions:
        function.body[:] = _simplify_blocks(function.body)
        _loop_forms(function.body)
        _numeric_for(function.body)
        function.body[:] = _simplify_blocks(function.body)
        _strip_final_return(function)
    _merge_declarations(main.body)
    checker = _Visibility()
    checker.function(main, set())
    if checker.errors:
        raise StructureError(f'{len(checker.errors)} variable reference(s) would not resolve lexically')
    for function in functions:
        _eliminate_continues(function)
        function.body[:] = _simplify_blocks(function.body)
    assign_names(functions, program.globals)
    counter = [0]
    _assign_labels(main.body, counter)

    printer = Printer(dialect)
    if main.params:
        names = ', '.join(printer.var(var) for var in main.params)
        printer.emit(0, f'local {names} = ...')
    printer.block(main.body, 0)
    return '\n'.join(printer.lines) + '\n'


def render_structured(root, wrapper, *, dialect='luau'):
    body = decompile_program(root, wrapper, dialect=dialect)
    return "-- Decompiled with NexusServices Deobfuscator\n\n" + body
