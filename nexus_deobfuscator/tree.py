"""Lua AST and printer: the decompiler's output representation.

Expression nodes (literals, variables, indexing, calls, operators, tables,
closures), statement nodes (local, assignment, if, while, repeat, for-in,
numeric for, return, break) and traversal helpers. The ``Printer`` renders
them as formatted Luau or Lua 5.2+ source: it is precedence-aware, writes
``obj:Method()`` and ``function a.b()`` sugar, chains ``elseif``, lays out long
table constructors over several lines, and handles each dialect's
differences.
"""

import math
import re

KEYWORDS = {
    'and', 'break', 'do', 'else', 'elseif', 'end', 'false', 'for', 'function', 'goto', 'if',
    'in', 'local', 'nil', 'not', 'or', 'repeat', 'return', 'then', 'true', 'until', 'while',
    'continue', 'export', 'type', 'typeof',
}
_IDENT = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')


def is_identifier(text):
    return bool(_IDENT.match(text)) and text not in KEYWORDS - {'continue', 'export', 'type', 'typeof'}


# --------------------------------------------------------------------------
# Variables


class Var:
    __slots__ = ('key', 'kind', 'name', 'hints', 'for_declared', 'merged', 'scope', 'alias')

    def __init__(self, key, kind, scope=None):
        self.key = key
        self.kind = kind            # 'param', 'local', 'temp'
        self.name = None
        self.hints = []
        self.for_declared = False
        self.merged = False
        self.scope = scope
        self.alias = None           # global name this local caches (e.g. local type = type)

    def __repr__(self):
        return f'Var({self.name or self.key})'


# --------------------------------------------------------------------------
# Expressions


class Expr:
    multi = False
    bound = None        # Var when the value was materialized into a temporary

    def children(self):
        return ()

    def walk(self):
        yield self
        if self.bound is not None:
            return
        for child in self.children():
            if child is not None:
                yield from child.walk()


class Lit(Expr):
    def __init__(self, value):
        self.value = value


class VarRef(Expr):
    def __init__(self, var):
        self.var = var


class Global(Expr):
    def __init__(self, name):
        self.name = name


class Index(Expr):
    def __init__(self, obj, key):
        self.obj, self.key = obj, key

    def children(self):
        return (self.obj, self.key)


class Call(Expr):
    def __init__(self, func, args, multi=False, self_obj=None, method=None):
        self.func, self.args, self.multi = func, list(args), multi
        self.self_obj, self.method = self_obj, method

    def children(self):
        parts = [self.self_obj] if self.method else [self.func]
        return tuple(parts + self.args)


class First(Expr):
    """Truncate a multi-valued expression to one value: ``(f())``."""

    def __init__(self, inner):
        self.inner = inner

    def children(self):
        return (self.inner,)


class Vararg(Expr):
    multi = True


class Bin(Expr):
    def __init__(self, op, left, right):
        self.op, self.left, self.right = op, left, right

    def children(self):
        return (self.left, self.right)


class Un(Expr):
    def __init__(self, op, operand):
        self.op, self.operand = op, operand

    def children(self):
        return (self.operand,)


class Table(Expr):
    def __init__(self):
        self.fields = []        # ('pos', expr) | ('key', key, value)
        self.open = True

    def children(self):
        result = []
        for field in self.fields:
            result.extend(field[1:])
        return tuple(result)


class Closure(Expr):
    def __init__(self, function):
        self.function = function

    def children(self):
        return ()


class Pack(Expr):
    """A VM tuple; only meaningful as an argument/return/assignment list."""

    def __init__(self, items):
        self.items = list(items)
        self.group = {}         # pending multi-assignment targets: index -> Target
        self.created = 0        # PackItem extractions taken from this tuple

    def children(self):
        return tuple(self.items)


class PackItem(Expr):
    def __init__(self, pack, index):
        self.pack, self.index = pack, index

    def children(self):
        return (self.pack,)


class IterState(Expr):
    def __init__(self, pack):
        self.pack = pack

    def children(self):
        return (self.pack,)


class ForValues(Pack):
    """Values yielded by a generic-for iterator."""

    def __init__(self, loop):
        super().__init__([])
        self.loop = loop


class Ref(Expr):
    """An assignment target pushed by GLOBAL_REFERENCE / TABLE_REFERENCE."""

    def __init__(self, target):
        self.target = target

    def children(self):
        return self.target.children()


# --------------------------------------------------------------------------
# Assignment targets


class VarTarget:
    def __init__(self, var):
        self.var = var

    def children(self):
        return ()


class GlobalTarget:
    def __init__(self, name):
        self.name = name

    def children(self):
        return ()


class IndexTarget:
    def __init__(self, obj, key):
        self.obj, self.key = obj, key

    def children(self):
        return (self.obj, self.key)


def target_read(target):
    if isinstance(target, VarTarget):
        return VarRef(target.var)
    if isinstance(target, GlobalTarget):
        return Global(target.name)
    return Index(target.obj, target.key)


# --------------------------------------------------------------------------
# Statements


class Stmt:
    def exprs(self):
        return ()

    def blocks(self):
        return ()


class LocalDecl(Stmt):
    def __init__(self, targets, values=None, function_form=False):
        self.targets, self.values = targets, values or []
        self.function_form = function_form

    def exprs(self):
        return tuple(self.values)


class ScopeDecl(Stmt):
    def __init__(self, scope):
        self.scope = scope       # Scope object with .vars

    def declared(self):
        return [var for var in self.scope.vars.values()
                if not var.for_declared and not var.merged and var.kind != 'param']


class Assign(Stmt):
    def __init__(self, targets, values):
        self.targets, self.values = targets, values

    def exprs(self):
        result = []
        for target in self.targets:
            result.extend(target.children())
        result.extend(self.values)
        return tuple(result)


class CallStmt(Stmt):
    def __init__(self, call):
        self.call = call

    def exprs(self):
        return (self.call,)


class If(Stmt):
    def __init__(self, cond, then, orelse):
        self.cond, self.then, self.orelse = cond, then, orelse

    def exprs(self):
        return (self.cond,)

    def blocks(self):
        return (self.then, self.orelse)


class While(Stmt):
    def __init__(self, cond, body):
        self.cond, self.body = cond, body
        self.label = None

    def exprs(self):
        return (self.cond,) if self.cond is not None else ()

    def blocks(self):
        return (self.body,)


class Repeat(Stmt):
    def __init__(self, body, cond):
        self.body, self.cond = body, cond
        self.label = None

    def exprs(self):
        return (self.cond,)

    def blocks(self):
        return (self.body,)


class ForIn(Stmt):
    def __init__(self, targets, values, body):
        self.targets, self.values, self.body = targets, values, body
        self.label = None

    def exprs(self):
        return tuple(self.values)

    def blocks(self):
        return (self.body,)


class ForNum(Stmt):
    def __init__(self, var, start, limit, step, body):
        self.var, self.start, self.limit, self.step, self.body = var, start, limit, step, body
        self.label = None

    def exprs(self):
        return tuple(item for item in (self.start, self.limit, self.step) if item is not None)

    def blocks(self):
        return (self.body,)


class Break(Stmt):
    pass


class Continue(Stmt):
    def __init__(self, loop=None):
        self.loop = loop


class Return(Stmt):
    def __init__(self, values):
        self.values = values

    def exprs(self):
        return tuple(self.values)


class Edge(Stmt):
    """Placeholder for stack-merge assignments on a control edge."""

    def __init__(self, kind, stack, loop=None):
        self.kind, self.stack, self.loop = kind, stack, loop
        self.assign = None

    def exprs(self):
        return tuple(self.assign.values) if self.assign else ()


class Comment(Stmt):
    def __init__(self, text):
        self.text = text


class Function:
    def __init__(self, params, vararg, body, identifier):
        self.params, self.vararg, self.body = params, vararg, body
        self.identifier = identifier


# --------------------------------------------------------------------------
# Traversal helpers


def iter_stmts(stmts):
    for stmt in stmts:
        yield stmt
        for block in stmt.blocks():
            yield from iter_stmts(block)


def stmt_exprs_deep(stmt):
    """Every expression in a statement, including nested blocks and closures."""
    if isinstance(stmt, LocalDecl) and getattr(stmt, 'defining', False):
        for value in stmt.values:
            for child in value.children():
                if child is not None:
                    yield from expr_deep(child)
    else:
        for expr in stmt.exprs():
            yield from expr_deep(expr)
    for block in stmt.blocks():
        for child in block:
            yield from stmt_exprs_deep(child)


def expr_deep(expr):
    for node in expr.walk():
        yield node
        if isinstance(node, Closure):
            for stmt in node.function.body:
                yield from stmt_exprs_deep(stmt)


def stmt_vars(stmt):
    """Variables read or written by a statement (deep)."""
    return set(stmt_vars_ordered(stmt))


def stmt_vars_ordered(stmt):
    """``stmt_vars`` in first-seen order, so naming does not depend on object ids."""
    result = {}
    for node in stmt_exprs_deep(stmt):
        if isinstance(node, VarRef):
            result.setdefault(node.var)
        if node.bound is not None:
            result.setdefault(node.bound)
    for inner in iter_stmts([stmt]):
        targets = getattr(inner, 'targets', None)
        if isinstance(inner, (Assign, LocalDecl)) and targets:
            for target in targets:
                if isinstance(target, VarTarget):
                    result.setdefault(target.var)
                elif isinstance(target, Var):
                    result.setdefault(target)
        if isinstance(inner, Edge) and inner.assign:
            for target in inner.assign.targets:
                if isinstance(target, VarTarget):
                    result.setdefault(target.var)
        if isinstance(inner, ForIn):
            result.update(dict.fromkeys(inner.targets))
        if isinstance(inner, ForNum):
            result.setdefault(inner.var)
        if isinstance(inner, ScopeDecl):
            result.update(dict.fromkeys(inner.declared()))
    return list(result)


def terminates(stmts):
    """True when control never falls off the end of ``stmts``."""
    if not stmts:
        return False
    last = stmts[-1]
    if isinstance(last, (Return, Break, Continue)):
        return True
    if isinstance(last, Edge):
        return last.kind in {'break', 'continue'}
    if isinstance(last, If):
        return terminates(last.then) and terminates(last.orelse)
    return False


# --------------------------------------------------------------------------
# Printing


_PRECEDENCE = {
    'or': 1, 'and': 2,
    '<': 3, '>': 3, '<=': 3, '>=': 3, '~=': 3, '==': 3,
    '..': 5, '+': 6, '-': 6, '*': 7, '/': 7, '//': 7, '%': 7,
    'unary': 8, '^': 10,
}
_RIGHT_ASSOC = {'..', '^'}
_COMPARE_NEGATION = {'==': '~=', '~=': '=='}
_BOOLEAN_OPS = {'==', '~=', '<', '>', '<=', '>='}


def lua_string(value):
    if isinstance(value, str):
        value = value.encode('utf-8')
    quote = '"'
    if value.count(b'"') > value.count(b"'"):
        quote = "'"
    escapes = {7: '\\a', 8: '\\b', 9: '\\t', 10: '\\n', 11: '\\v', 12: '\\f', 13: '\\r', 92: '\\\\'}
    output = []
    for position, byte in enumerate(value):
        if byte in escapes:
            output.append(escapes[byte])
        elif chr(byte) == quote:
            output.append('\\' + quote)
        elif 32 <= byte <= 126:
            output.append(chr(byte))
        else:
            output.append(f'\\{byte:03d}')
    return quote + ''.join(output) + quote


def lua_number(value):
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, int):
        return str(value)
    if math.isnan(value):
        return '(0 / 0)'
    if math.isinf(value):
        return 'math.huge' if value > 0 else '-math.huge'
    if value == int(value) and abs(value) < 1e16:
        return f'{int(value)}.0'
    return repr(value)


def is_boolean_valued(expr):
    expr = _strip(expr)
    if isinstance(expr, Bin) and expr.op in _BOOLEAN_OPS:
        return True
    if isinstance(expr, Un) and expr.op == 'not':
        return True
    if isinstance(expr, Lit) and isinstance(expr.value, bool):
        return True
    return False


def _strip(expr):
    return expr


def simplify_not(expr, condition=False):
    """Collapse ``not not x`` where it cannot change the result, and fold Boolean literals."""
    while isinstance(expr, Un) and expr.op == 'not' and expr.bound is None:
        operand = expr.operand
        if isinstance(operand, Lit) and isinstance(operand.value, bool):
            return Lit(not operand.value)
        if (isinstance(operand, Un) and operand.op == 'not' and operand.bound is None
                and (condition or is_boolean_valued(operand.operand))):
            expr = operand.operand
            continue
        break
    return expr


def negate(expr):
    """Logical negation used for structuring decisions (truthiness-preserving)."""
    if isinstance(expr, Un) and expr.op == 'not' and expr.bound is None:
        return expr.operand
    return Un('not', expr)


class Printer:
    def __init__(self, dialect='luau'):
        self.dialect = dialect
        self.lines = []
        self.label_counter = 0

    # -- names
    def var(self, var):
        return var.name

    def global_name(self, name):
        text = name.decode('utf-8', errors='surrogateescape') if isinstance(name, bytes) else str(name)
        if is_identifier(text):
            return text
        environment = 'getfenv()' if self.dialect == 'luau' else '_ENV'
        return f'{environment}[{lua_string(name)}]'

    # -- expressions
    def expr(self, expr, indent=0, precedence=0, define=False):
        if expr.bound is not None and not define:
            return self.var(expr.bound)
        if isinstance(expr, Lit):
            value = expr.value
            if value is None:
                return 'nil'
            if isinstance(value, (bytes, str)):
                return lua_string(value)
            return self._wrap(lua_number(value), 11 if not (isinstance(value, (int, float))
                                                          and not isinstance(value, bool)
                                                          and value < 0) else _PRECEDENCE['unary'],
                              precedence)
        if isinstance(expr, VarRef):
            return self.var(expr.var)
        if isinstance(expr, Global):
            return self.global_name(expr.name)
        if isinstance(expr, Index):
            obj = self.prefix(expr.obj, indent)
            key = expr.key
            if (isinstance(key, Lit) and key.bound is None and isinstance(key.value, bytes)
                    and is_identifier(key.value.decode('latin-1'))):
                return f'{obj}.{key.value.decode("latin-1")}'
            return f'{obj}[{self.expr(key, indent)}]'
        if isinstance(expr, Call):
            args = self.expr_list(expr.args, indent)
            if expr.method:
                return f'{self.prefix(expr.self_obj, indent)}:{expr.method}({args})'
            return f'{self.prefix(expr.func, indent)}({args})'
        if isinstance(expr, First):
            return self.expr(expr.inner, indent, precedence)
        if isinstance(expr, Vararg):
            return '...'
        if isinstance(expr, Bin):
            return self._binary(expr, indent, precedence)
        if isinstance(expr, Un):
            return self._unary(expr, indent, precedence)
        if isinstance(expr, Table):
            return self._table(expr, indent)
        if isinstance(expr, Closure):
            return self._function(expr.function, indent)
        if isinstance(expr, PackItem):
            if isinstance(expr.pack, Pack) and expr.pack.bound is None:
                items = expr.pack.items
                position = expr.index - 1
                if position < len(items) - 1 or (position == len(items) - 1 and not items[-1].multi):
                    return self.expr(items[position], indent, precedence)
                if position == len(items) - 1 and items[-1].multi:
                    return self.expr(First(items[-1]), indent, precedence)
                if not items or not items[-1].multi:
                    return 'nil'
            return f'select({expr.index}, {self.expr_list([expr.pack], indent)})'
        if isinstance(expr, Pack):
            return self.expr_list(expr.items, indent)
        raise ValueError(f'cannot print {type(expr).__name__}')

    def prefix(self, expr, indent):
        text = self.expr(expr, indent, 11)
        if expr.bound is None and isinstance(expr, (Lit, Table, Closure, Bin, Un, Vararg)):
            return f'({text})'
        if expr.bound is None and isinstance(expr, Global) and not text[:1].isalpha() and text[:1] != '_':
            return text
        return text

    def _wrap(self, text, own, required):
        return f'({text})' if own < required else text

    def _binary(self, expr, indent, precedence):
        op = expr.op
        own = _PRECEDENCE[op]
        if op in _RIGHT_ASSOC:
            left = self.expr(expr.left, indent, own + 1)
            right = self.expr(expr.right, indent, own)
        else:
            left = self.expr(expr.left, indent, own)
            right = self.expr(expr.right, indent, own + 1)
        separator = ' '
        if (len(left.rsplit('\n', 1)[-1]) + len(right.split('\n', 1)[0]) + 4 * indent > 100
                and op in ('+', '-', 'and', 'or', '..')):
            separator = '\n' + '    ' * (indent + 1)
        return self._wrap(f'{left} {op}{separator}{right}', own, precedence)

    def _unary(self, expr, indent, precedence):
        simplified = simplify_not(expr)
        if simplified is not expr:
            return self.expr(simplified, indent, precedence, define=True)
        operand = expr.operand
        if expr.op == 'not' and operand.bound is None and isinstance(operand, Bin) \
                and operand.op in _COMPARE_NEGATION:
            return self._binary(Bin(_COMPARE_NEGATION[operand.op], operand.left, operand.right),
                                indent, precedence)
        own = _PRECEDENCE['unary']
        inner = self.expr(operand, indent, own)
        if expr.op == 'not':
            text = f'not {inner}'
        elif expr.op == '-':
            text = f'- {inner}' if inner.startswith('-') else f'-{inner}'
        else:
            text = f'{expr.op}{inner}'
        return self._wrap(text, own, precedence)

    def expr_list(self, items, indent, tail_parens=True):
        rendered = []
        for position, item in enumerate(items):
            last = position == len(items) - 1
            if item.multi and not last and item.bound is None:
                rendered.append(self.expr(First(item), indent))
            elif last and item.bound is None and isinstance(item, Pack):
                rendered.append(self.expr_list(item.items, indent))
            elif last and tail_parens and item.bound is None and self._truncated_tail(item):
                rendered.append(f'({self.expr(item, indent)})')
            else:
                rendered.append(self.expr(item, indent))
        return ', '.join(text for text in rendered if text != '')

    @staticmethod
    def _truncated_tail(item):
        if isinstance(item, Call) and not item.multi:
            return True
        if isinstance(item, First) and item.inner.bound is None and (
                item.inner.multi or isinstance(item.inner, Call)):
            return True
        return False

    @staticmethod
    def _may_overwrite(key, count):
        """Whether a later key can hit slots 1..count.

        Lua stores positional fields after the keyed ones, so they would win over it.
        """
        if not isinstance(key, Lit) or key.bound is not None:
            return True
        return isinstance(key.value, (int, float)) and key.value in range(1, count + 1)

    def _table(self, table, indent):
        if not table.fields:
            return '{}'
        parts = []
        position_count = 0
        fields = list(table.fields)
        converted = []
        expected = 1
        for field in fields:
            if field[0] == 'pos':
                break
            key = field[1]
            if (isinstance(key, Lit) and key.bound is None and isinstance(key.value, int)
                    and not isinstance(key.value, bool) and key.value == expected):
                converted.append(('pos', field[2]))
                expected += 1
            else:
                break
        if converted and len(converted) == len(fields):
            # A trailing nil in a positional constructor is equivalent to ``[n] = nil``.
            fields = converted
        elif converted and not any(
                field[0] == 'pos' or self._may_overwrite(field[1], len(converted))
                for field in fields[len(converted):]):
            fields = converted + fields[len(converted):]
        table = Table.__new__(Table)
        table.fields = fields
        for number, field in enumerate(table.fields):
            last = number == len(table.fields) - 1
            if field[0] == 'pos':
                value = field[1]
                if value.multi and not last and value.bound is None:
                    parts.append(self.expr(First(value), indent + 1))
                elif last and value.bound is None and self._truncated_tail(value):
                    parts.append(f'({self.expr(value, indent + 1)})')
                else:
                    parts.append(self.expr(value, indent + 1))
                position_count += 1
            else:
                key, value = field[1], field[2]
                if (isinstance(key, Lit) and key.bound is None and isinstance(key.value, bytes)
                        and is_identifier(key.value.decode('latin-1'))):
                    name = key.value.decode('latin-1')
                    parts.append(f'{name} = {self.expr(value, indent + 1)}')
                else:
                    parts.append(f'[{self.expr(key, indent + 1)}] = {self.expr(value, indent + 1)}')
        single = '{' + ', '.join(parts) + '}'
        if len(single) <= 80 and '\n' not in single:
            return single
        pad = '    ' * (indent + 1)
        return '{\n' + ',\n'.join(pad + part for part in parts) + '\n' + '    ' * indent + '}'

    def _function(self, function, indent):
        params = [self.var(var) for var in function.params]
        if function.vararg:
            params.append('...')
        saved = self.lines
        self.lines = []
        self.block(function.body, indent + 1)
        body = self.lines
        self.lines = saved
        header = f'function({", ".join(params)})'
        if not body:
            return header + ' end'
        return header + '\n' + '\n'.join(body) + '\n' + '    ' * indent + 'end'

    # -- statements
    def emit(self, indent, text):
        pad = '    ' * indent
        for number, line in enumerate(text.split('\n')):
            self.lines.append((pad if number == 0 else '') + line)

    def target(self, target, indent):
        if isinstance(target, VarTarget):
            return self.var(target.var)
        if isinstance(target, Var):
            return self.var(target)
        if isinstance(target, GlobalTarget):
            return self.global_name(target.name)
        return self.expr(Index(target.obj, target.key), indent)

    def block(self, stmts, indent, loop_label=None):
        previous = None
        for stmt in stmts:
            start = len(self.lines)
            self.statement(stmt, indent, loop_label)
            if len(self.lines) == start:
                continue
            # Space declarations and callbacks by statement boundaries only.
            section = isinstance(stmt, (LocalDecl, Assign, CallStmt)) and any(
                isinstance(node, Closure) for expr in stmt.exprs() for node in expr.walk())
            group = None
            if isinstance(stmt, Assign) and len(stmt.targets) == 1:
                target = stmt.targets[0]
                if isinstance(target, IndexTarget) and isinstance(target.obj, VarRef):
                    group = target.obj.var
            if previous is not None:
                was_section, last_group = previous
                if section or was_section or (indent == 0 and group is not last_group):
                    self.lines.insert(start, '')
            previous = section, group

    def statement(self, stmt, indent, loop_label=None):
        if isinstance(stmt, ScopeDecl):
            names = [self.var(var) for var in stmt.declared()]
            if names:
                self.emit(indent, 'local ' + ', '.join(names))
        elif isinstance(stmt, LocalDecl):
            names = ', '.join(self.target(target, indent) for target in stmt.targets)
            if stmt.function_form:
                function = stmt.values[0].function
                rendered = self._function(function, indent)
                self.emit(indent, f'local function {names}' + rendered[len('function'):])
            elif stmt.values and getattr(stmt, 'defining', False):
                self.emit(indent, f'local {names} = ' + ', '.join(
                    self.expr(value, indent, define=True) for value in stmt.values))
            elif stmt.values:
                values = self.expr_list(stmt.values, indent, len(stmt.targets) > len(stmt.values))
                if len(names) + len(values) + 9 > 100 and len(stmt.targets) > 1 and '\n' not in values:
                    self.emit(indent, f'local {names} =')
                    self.emit(indent + 1, values)
                else:
                    self.emit(indent, f'local {names} = {values}')
            else:
                self.emit(indent, f'local {names}')
        elif isinstance(stmt, Assign):
            targets = ', '.join(self.target(target, indent) for target in stmt.targets)
            if (len(stmt.targets) == 1 and len(stmt.values) == 1
                    and isinstance(stmt.values[0], Closure) and stmt.values[0].bound is None
                    and isinstance(stmt.targets[0], (GlobalTarget, IndexTarget))
                    and self._function_name(stmt.targets[0])):
                rendered = self._function(stmt.values[0].function, indent)
                self.emit(indent, f'function {self._function_name(stmt.targets[0])}'
                          + rendered[len('function'):])
            else:
                values = self.expr_list(stmt.values, indent, len(stmt.targets) > len(stmt.values))
                self.emit(indent, f'{targets} = {values}')
        elif isinstance(stmt, CallStmt):
            self.emit(indent, self.expr(stmt.call, indent))
        elif isinstance(stmt, If):
            self._if(stmt, indent, loop_label, 'if')
            self.emit(indent, 'end')
        elif isinstance(stmt, While):
            cond = 'true' if stmt.cond is None else self.expr(simplify_not(stmt.cond, True), indent)
            self.emit(indent, f'while {cond} do')
            self._loop_body(stmt, indent)
            self.emit(indent, 'end')
        elif isinstance(stmt, Repeat):
            self.emit(indent, 'repeat')
            self._loop_body(stmt, indent)
            self.emit(indent, f'until {self.expr(simplify_not(stmt.cond, True), indent)}')
        elif isinstance(stmt, ForIn):
            names = ', '.join(self.var(var) for var in stmt.targets) or '_'
            self.emit(indent, f'for {names} in {self.expr_list(stmt.values, indent)} do')
            self._loop_body(stmt, indent)
            self.emit(indent, 'end')
        elif isinstance(stmt, ForNum):
            parts = [self.expr(stmt.start, indent), self.expr(stmt.limit, indent)]
            if stmt.step is not None:
                parts.append(self.expr(stmt.step, indent))
            self.emit(indent, f'for {self.var(stmt.var)} = {", ".join(parts)} do')
            self._loop_body(stmt, indent)
            self.emit(indent, 'end')
        elif isinstance(stmt, Break):
            self.emit(indent, 'break')
        elif isinstance(stmt, Continue):
            label = getattr(stmt.loop, 'label', None) if stmt.loop is not None else loop_label
            if self.dialect == 'luau' or label is None:
                self.emit(indent, 'continue')
            else:
                self.emit(indent, f'goto {label}')
        elif isinstance(stmt, Return):
            if stmt.values:
                self.emit(indent, f'return {self.expr_list(stmt.values, indent)}')
            else:
                self.emit(indent, 'return')
        elif isinstance(stmt, Edge):
            if stmt.assign is not None:
                self.statement(stmt.assign, indent, loop_label)
            if stmt.kind == 'break':
                self.emit(indent, 'break')
            elif stmt.kind == 'continue':
                self.statement(Continue(stmt.loop), indent, loop_label)
        elif isinstance(stmt, Comment):
            for line in stmt.text.splitlines():
                self.emit(indent, '-- ' + line)
        else:
            raise ValueError(f'cannot print {type(stmt).__name__}')

    def _function_name(self, target):
        if isinstance(target, GlobalTarget):
            text = target.name.decode('latin-1') if isinstance(target.name, bytes) else str(target.name)
            return text if is_identifier(text) else None
        if isinstance(target, IndexTarget):
            key = target.key
            if not (isinstance(key, Lit) and key.bound is None and isinstance(key.value, bytes)
                    and is_identifier(key.value.decode('latin-1'))):
                return None
            obj = target.obj
            if obj.bound is not None:
                base = self.var(obj.bound)
            elif isinstance(obj, VarRef):
                base = self.var(obj.var)
            elif isinstance(obj, Global) and is_identifier(obj.name.decode('latin-1')):
                base = obj.name.decode('latin-1')
            elif isinstance(obj, Index):
                inner = self._function_name(IndexTarget(obj.obj, obj.key))
                if inner is None:
                    return None
                base = inner
            else:
                return None
            return f'{base}.{key.value.decode("latin-1")}'
        return None

    def _if(self, stmt, indent, loop_label, keyword):
        cond = self.expr(simplify_not(stmt.cond, True), indent)
        self.emit(indent, f'{keyword} {cond} then')
        self.block(stmt.then, indent + 1, loop_label)
        orelse = stmt.orelse
        if len(orelse) == 1 and isinstance(orelse[0], If):
            self._if(orelse[0], indent, loop_label, 'elseif')
        elif orelse:
            self.emit(indent, 'else')
            self.block(orelse, indent + 1, loop_label)

    def _loop_body(self, loop, indent):
        if loop.label is not None and self.dialect != 'luau':
            self.emit(indent + 1, 'do')
            self.block(loop.body, indent + 2, loop.label)
            self.emit(indent + 1, 'end')
            self.emit(indent + 1, f'::{loop.label}::')
        else:
            self.block(loop.body, indent + 1, loop.label)
