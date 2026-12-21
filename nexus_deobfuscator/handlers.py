"""Handler analysis: stage 4 of the deobfuscation pipeline.

Every build shuffles opcode numbers and rewrites handler bodies, so the
instruction set is recovered from the wrapper itself. Each handler's AST is
classified by shape into an operation (LOAD_CONSTANT, CALL, CONDITIONAL_JUMP,
TABLE_GET, ...) with its stack effect, operand mode, control flow and branch
polarity. CALL handlers are also inspected to learn which opcodes are method
calls and which keep every return value.

Input:  the ``Wrapper`` handlers and decoded prototypes.
Output: semantics bound onto each ``Instruction``; ``call_modes`` for calls.
"""

from copy import copy
from dataclasses import dataclass, field
from luaparser import astnodes as n
from .syntax import name, source, walk


_BINARY = {
    'AddOp': 'ADD', 'SubOp': 'SUB', 'MultOp': 'MUL', 'FloatDivOp': 'DIV',
    'FloorDivOp': 'FLOOR_DIV', 'ModOp': 'MOD', 'ExpoOp': 'POW',
    'ConcatOp': 'CONCAT', 'Concat': 'CONCAT', 'EqToOp': 'EQ', 'NotEqToOp': 'NE',
    'LessThanOp': 'LT', 'LessOrEqThanOp': 'LE', 'GreaterThanOp': 'GT',
    'GreaterOrEqThanOp': 'GE', 'AndLoOp': 'AND', 'OrLoOp': 'OR',
}


@dataclass(frozen=True)
class HandlerHelpers:
    push: str | None
    pop: str | None
    peek: str | None
    operand: str | None
    pc: str | None
    constant_pool: str | None
    scope_values_field: str | None
    arguments: str | None
    operators: dict = field(default_factory=dict, compare=False, repr=False)


@dataclass(frozen=True)
class HandlerSemantics:
    operation: str
    operand_mode: str | None = None
    stack_pop: int | None = None
    stack_push: int | None = None
    control_flow: str = 'fallthrough'
    branch_when: str | None = None


def _stack_role(fn):
    """Some builds use extra parameters as scratch locals, including in pop."""
    nodes = list(walk(fn.body))
    if not any(isinstance(node, n.Return) for node in nodes):
        return 'push' if fn.args else None
    for stmt in nodes:
        if isinstance(stmt, n.Assign):
            for target, value in zip(stmt.targets, stmt.values):
                if (isinstance(value, n.SubOp) and name(target)
                        and name(value.left) == name(target)
                        and isinstance(value.right, n.Number) and value.right.n == 1):
                    return 'pop'
    return 'peek' if not fn.args else None


def _operator_tables(body):
    """Index pure, single-return operator helpers by local table and numeric slot."""
    operators = {}
    for stmt in body:
        if not isinstance(stmt, n.Assign):
            continue
        for target, fn in zip(stmt.targets, stmt.values):
            if not (isinstance(target, n.Index) and name(target.value)
                    and isinstance(target.idx, n.Number)):
                continue
            key = (name(target.value), target.idx.n)
            operators.pop(key, None)
            if not (isinstance(fn, n.AnonymousFunction) and len(fn.body.body) == 1):
                continue
            ret = fn.body.body[0]
            if not isinstance(ret, n.Return) or len(ret.values) != 1:
                continue
            expr, op = _expression(ret.values[0])
            if op:
                operands = [expr.left, expr.right]
            elif isinstance(expr, (n.UMinusOp, n.ULNotOp, n.ULengthOP)):
                operands = [expr.operand]
            else:
                continue
            # Only direct argument order is supported. Never fold composite helpers.
            params = [name(arg) for arg in fn.args]
            if (all(params) and len(set(params)) == len(params)
                    and params == [name(arg) for arg in operands]):
                operators[key] = ret.values[0]
    return operators


def _resolve_operator(expr, operators):
    """Substitute actual operands without mutating the shared definition or handler."""
    if not (isinstance(expr, n.Call) and isinstance(expr.func, n.Index)
            and isinstance(expr.func.idx, n.Number)):
        return expr
    template = operators.get((name(expr.func.value), expr.func.idx.n))
    if template is None:
        return expr
    inner, op = _expression(template)
    result = copy(inner)
    if op and len(expr.args) == 2:
        result.left, result.right = expr.args
    elif not op and len(expr.args) == 1:
        result.operand = expr.args[0]
    else:
        return expr
    if inner is template:
        return result
    floor = copy(template)
    floor.args = [result]
    return floor


def _derive_helpers(wrapper):
    """Recover stack helper names from the interpreter's stack-mode setup."""
    setup = []
    for statement in wrapper.interpreter.body.body:
        if isinstance(statement, n.LocalFunction):
            break
        setup.append(statement)

    assigned = []
    for statement in setup:
        for node in walk(statement):
            if not isinstance(node, (n.Assign, n.LocalAssign)):
                continue
            for target, value in zip(node.targets, node.values):
                if isinstance(value, n.AnonymousFunction) and name(target):
                    assigned.append((name(target), value))

    roles = {}
    for identifier, fn in assigned:
        roles.setdefault(_stack_role(fn), identifier)
    dispatch = wrapper.dispatch_function
    operand = name(dispatch.args[1]) if len(dispatch.args) > 1 else None
    arguments = name(wrapper.interpreter.args[2]) if len(wrapper.interpreter.args) > 2 else None

    # The VM's PC is the state local initialized from the prototype entry.
    pc = None
    constant_pool = None
    scope_values_field = None
    for statement in wrapper.interpreter.body.body:
        if not isinstance(statement, n.LocalAssign):
            continue
        for value in statement.values:
            if not isinstance(value, n.Table):
                continue
            empty_fields = [field for field in value.fields
                            if isinstance(field.value, n.Table) and not field.value.fields]
            if empty_fields:
                scope_values_field = name(empty_fields[0].key)
                break
        if scope_values_field:
            break
    for statement in wrapper.interpreter.body.body:
        if not isinstance(statement, n.LocalAssign):
            continue
        for target, value in zip(statement.targets, statement.values):
            if (type(value).__name__ == 'Index'
                    and getattr(value.notation, 'name', '') == 'DOT'
                    and isinstance(value.value, n.Name)
                    and name(value.value) == name(wrapper.interpreter.args[0])):
                if type(target).__name__ == 'Name' and isinstance(value.idx, n.Name):
                    if pc is None:
                        pc = name(target)
                    elif constant_pool is None:
                        constant_pool = name(target)
    return HandlerHelpers(roles.get('push'), roles.get('pop'), roles.get('peek'),
                          operand, pc, constant_pool, scope_values_field, arguments,
                          _operator_tables(wrapper.body))


def _operator(node):
    return _BINARY.get(type(node).__name__)


def _push_expressions(body, helpers):
    helper = helpers.push
    if helper is None:
        return []
    result = []
    for node in walk(body):
        if isinstance(node, n.Call) and name(node.func) == helper and node.args:
            result.append(_resolve_operator(node.args[0], helpers.operators))
    return result


def _all_matching(expressions, predicate):
    return bool(expressions) and all(predicate(expression) for expression in expressions)


def _expression(node):
    """Peel semantic wrappers while preserving the underlying expression AST."""
    if isinstance(node, n.Call) and source(node.func) == 'math.floor' and len(node.args) == 1:
        argument = node.args[0]
        if type(argument).__name__ == 'FloatDivOp':
            return argument, 'FLOOR_DIV'
    operator = _operator(node)
    return (node, operator) if operator else (node, None)


def _binary_operand_mode(body, expression, helpers):
    pops = sum(1 for node in walk(body)
               if isinstance(node, n.Call) and name(node.func) == helpers.pop)
    constant_locals = {
        name(node.targets[0])
        for node in walk(body)
        if isinstance(node, (n.Assign, n.LocalAssign)) and node.targets and node.values
        and type(node.targets[0]).__name__ == 'Name'
        and type(node.values[0]).__name__ == 'Index'
        and name(node.values[0].value) == helpers.constant_pool
    }
    if type(expression).__name__ in _BINARY:
        left_names = {name(node) for node in walk(expression.left) if isinstance(node, n.Name)}
        right_names = {name(node) for node in walk(expression.right) if isinstance(node, n.Name)}
        if left_names & constant_locals:
            return 'stack-constant-left'
        if right_names & constant_locals:
            return 'stack-constant-right'
    pool_reads = [node for node in walk(expression)
                  if type(node).__name__ == 'Index' and name(node.value) == helpers.constant_pool]
    if pool_reads:
        if type(expression).__name__ in _BINARY:
            left_nodes = list(walk(expression.left))
            right_nodes = list(walk(expression.right))
            if any(node is expression.left or node in left_nodes for node in pool_reads):
                return 'stack-constant-left'
            if any(node is expression.right or node in right_nodes for node in pool_reads):
                return 'stack-constant-right'
        return 'constant'
    if pops >= 2:
        return 'stack'
    if pops == 1:
        return 'stack-constant'
    if helpers.operand and any(isinstance(node, n.Name) and name(node) == helpers.operand
                               for node in walk(expression)):
        return 'operand'
    return 'handler-derived'


def _effect_count(node, helper):
    """Maximum helper-call count along one path; loops are dynamic by definition."""
    if helper is None or not isinstance(node, n.Node):
        return 0
    if isinstance(node, n.AnonymousFunction):
        return 0
    if isinstance(node, n.If):
        test_count = _effect_count(node.test, helper)
        if test_count is None:
            return None
        left = _effect_count(node.body, helper)
        right = _effect_count(node.orelse, helper)
        if left is None or right is None:
            return None
        return test_count + max(left, right)
    if isinstance(node, (n.Fornum, n.Forin, n.While, n.Repeat)):
        children = [value for key, value in vars(node).items()
                    if not key.startswith('_') and key != 'comments']
        if any(_effect_count(child, helper) not in (0, None) for child in children):
            return None
        if any(_effect_count(child, helper) is None for child in children):
            return None
        return sum(_effect_count(child, helper) or 0 for child in children)

    own = int(isinstance(node, n.Call) and name(node.func) == helper)
    total = own
    for key, value in vars(node).items():
        if key.startswith('_') or key == 'comments':
            continue
        values = value if isinstance(value, list) else [value]
        for child in values:
            if not isinstance(child, n.Node):
                continue
            count = _effect_count(child, helper)
            if count is None:
                return None
            total += count
    return total


def _branch_condition(nodes, helpers):
    for node in nodes:
        if not isinstance(node, n.If):
            continue
        if not any(isinstance(part, n.Assign)
                   and any(name(target) == helpers.pc for target in part.targets)
                   for part in walk(node.body)):
            continue
        test = node.test
        if type(test).__name__ == 'ULNotOp':
            return 'false'
        if isinstance(test, n.Call) and name(test.func) == helpers.pop:
            return 'true'
        if type(test).__name__ == 'EqToOp':
            if any(type(part).__name__ == 'Nil' for part in walk(test)):
                return 'nil'
            if any(type(part).__name__ == 'FalseExpr' for part in walk(test)):
                return 'false'
        if type(test).__name__ == 'NotEqToOp':
            if any(type(part).__name__ == 'Nil' for part in walk(test)):
                return 'not-nil'
            if any(type(part).__name__ == 'FalseExpr' for part in walk(test)):
                return 'true'
    return None


def call_modes(wrapper):
    """Recover per-opcode method-call and multi-return flags from CALL handlers."""
    tuple_packers = set()
    for statement in wrapper.body:
        if not isinstance(statement, n.LocalFunction):
            continue
        if not any(type(argument).__name__ == 'Varargs' for argument in statement.args):
            continue
        if any(isinstance(node, n.Table)
               and {'n', 'tag'} <= {name(field.key) for field in node.fields if field.key}
               for node in walk(statement)):
            tuple_packers.add(name(statement.name))

    method_opcodes, multret_opcodes = set(), set()
    helpers = _derive_helpers(wrapper)
    for body in wrapper.handlers.values():
        if classify(body, helpers) != 'CALL':
            continue
        for branch in (node for node in walk(body) if isinstance(node, n.If)):
            values = set()
            for comparison in walk(branch.test):
                if type(comparison).__name__ != 'EqToOp':
                    continue
                if isinstance(comparison.left, n.Name) and isinstance(comparison.right, n.Number):
                    values.add(int(comparison.right.n))
                elif isinstance(comparison.right, n.Name) and isinstance(comparison.left, n.Number):
                    values.add(int(comparison.left.n))
            if not values:
                continue
            branch_nodes = list(walk(branch.body))
            is_method = (any(isinstance(node, n.Fornum) for node in branch_nodes)
                         and any(isinstance(node, n.Name) and name(node) == 'self'
                                 for node in branch_nodes))
            is_multret = any(isinstance(node, n.Call) and name(node.func) in tuple_packers
                             for node in branch_nodes)
            if is_method:
                method_opcodes.update(values)
            if is_multret:
                multret_opcodes.update(values)
    return {'method': sorted(method_opcodes), 'multret': sorted(multret_opcodes)}


def classify(body, helpers: HandlerHelpers):
    """Name a handler from its stack effects and output expression, not local names."""
    nodes = list(walk(body))
    pushes = _push_expressions(body, helpers)
    text = source(body)

    # Unresolved numeric operator calls must not fall through to tuple unwrapping.
    if any(isinstance(item, n.Call) and isinstance(item.func, n.Index)
           and isinstance(item.func.idx, n.Number) for item in pushes):
        return 'UNCLASSIFIED'

    if '.iterator' in text and '.control' in text:
        return 'ITERATOR_NEXT'

    # The guard handlers signal an invalid/missing dispatch result by returning nil.
    returns = [node for node in nodes if isinstance(node, n.Return)]
    if returns and not pushes and any(
            isinstance(value, n.Nil) for node in returns for value in node.values):
        return 'HANDLER_GUARD'

    # A value range returned from the dispatcher's helper is a VM return instruction.
    if returns and not pushes:
        return 'RETURN_RANGE' if any(node.values for node in returns) else 'RETURN_EMPTY'

    if pushes and any(type(item).__name__ in {'Call', 'Invoke'}
                      and any(isinstance(node, n.Name) and name(node) == helpers.operand
                              for node in walk(item)) for item in pushes):
        if any(type(item).__name__ in {'Call', 'Invoke'} for item in pushes):
            return 'PACK_STACK_RANGE'

    # Stack-descriptor records carry operation tags in their own fields.
    for item in pushes:
        if not isinstance(item, n.Table):
            continue
        fields = {name(field.key): field.value for field in item.fields if field.key}
        if 'iterator' in fields:
            return 'ITERATOR_STATE'
        if 'mode' in fields and isinstance(fields['mode'], n.Number):
            return {1: 'GLOBAL_REFERENCE', 2: 'TABLE_REFERENCE'}.get(fields['mode'].n,
                                                                       'REFERENCE_DESCRIPTOR')

    if 'iterator' in text and 'control' in text:
        return 'ITERATOR_NEXT'

    # Control-flow and lexical-scope updates consume no ordinary result value.
    if not pushes and helpers.pc and helpers.operand:
        jumps = [node for node in nodes if isinstance(node, n.Assign)
                 and any(name(target) == helpers.pc for target in node.targets)
                 and any(name(value) == helpers.operand for value in node.values)]
        if jumps:
            return 'CONDITIONAL_JUMP' if any(isinstance(node, n.If) for node in nodes) else 'JUMP'

    if helpers.scope_values_field and f'.{helpers.scope_values_field}[' in text and '= {' in text:
        return 'MARK_LOCAL' if any(type(field.value).__name__ in {'TrueExpr', 'True'}
                                   for node in nodes if isinstance(node, n.Table)
                                   for field in node.fields) else 'STORE_LOCAL'

    if any(type(node).__name__ == 'Index' and type(node.idx).__name__ == 'AddOp'
           and helpers.operand and any(isinstance(part, n.Name) and name(part) == helpers.operand
                                       for part in walk(node.idx))
           for node in nodes) and pushes:
        return 'LOAD_CHILD_CLOSURE'

    if any(isinstance(node, n.Table)
           and {name(field.key) for field in node.fields if field.key} >= {'n', 'tag'}
           for node in nodes) and any(isinstance(node, n.Fornum) for node in nodes):
        return 'LOAD_VARARGS'

    if helpers.arguments and any(
            isinstance(node, n.Index) and name(node.value) == helpers.arguments
            and any(type(part).__name__ == 'ULengthOP' for part in walk(node.idx))
            for node in nodes):
        return 'LOAD_VARARG'

    if any(isinstance(node, n.Fornum) for node in nodes) and '.mode' in text:
        return 'ASSIGN_REFERENCES'

    if '.mode' in text and ('.tbl' in text or '.name' in text):
        if any(isinstance(node, n.Assign) and any(type(target).__name__ == 'Index'
                                                  and getattr(target.idx, 'n', None) == 2
                                                  for target in node.targets)
               for node in nodes):
            return 'MARK_CAPTURED'
        return 'LOAD_REFERENCE'

    if any(isinstance(node, n.Assign) and any(type(target).__name__ == 'Index'
                                              and getattr(target.idx, 'n', None) == 2
                                              for target in node.targets)
           and any(type(value).__name__ in {'TrueExpr', 'True'} for value in node.values)
           for node in nodes):
        return 'MARK_CAPTURED'

    for node in nodes:
        if not isinstance(node, (n.Assign, n.LocalAssign)):
            continue
        for target, value in zip(node.targets, node.values):
            if type(target).__name__ == 'Name' and type(value).__name__ == 'Index':
                if name(value.value) == name(target):
                    return 'SCOPE_LEAVE'
            if type(target).__name__ == 'Name' and isinstance(value, n.Table):
                if any(type(field.value).__name__ == 'Name' and name(field.value) == name(target)
                       for field in value.fields):
                    return 'SCOPE_ENTER'

    # Recognize operators beneath wrappers such as math.floor(dividend / divisor).
    decoded_expressions = [_expression(item) for item in pushes]
    decoded_ops = [operator for _, operator in decoded_expressions]
    if _all_matching(decoded_ops, lambda value: value is not None):
        if len(set(decoded_ops)) == 1:
            operator = decoded_ops[0]
            expression = decoded_expressions[0][0]
            operand_mode = _binary_operand_mode(body, expression, helpers)
            return operator + ('_CONST' if 'constant' in operand_mode else '')
    if any(type(node).__name__ in {'ULengthOP', 'LengthOp', 'LenOp'}
           for item in pushes for node in walk(item)):
        return 'LENGTH'
    if any(type(node).__name__ == 'AnonymousFunction' for item in pushes for node in walk(item)):
        return 'CLOSURE'

    # Call handlers unpack a packed argument tuple and preserve Lua's multiple returns.
    if pushes and any('.n' in source(item) and any(isinstance(node, n.Call) for node in walk(item))
                      for item in pushes):
        return 'CALL'

    if any(isinstance(node, n.Fornum) for node in nodes) and 'gv(' in text:
        return 'TABLE_SET_RANGE'

    if len(pushes) == 1 and type(pushes[0]).__name__ == 'Call':
        if any(isinstance(node, n.Call) and name(node.func) == helpers.pop for node in walk(pushes[0])):
            return 'UNWRAP_TUPLE'

    indexed_assignments = [node for node in nodes if isinstance(node, (n.Assign, n.LocalAssign))
                           and any(type(target).__name__ == 'Index' for target in node.targets)]
    if indexed_assignments:
        if any(isinstance(node, n.Fornum) for node in nodes) and '.mode' in text:
            return 'ASSIGN_REFERENCES'
        if any(isinstance(node, n.Fornum) for node in nodes) and 'gv(' in text:
            return 'TABLE_SET_RANGE'
        if any(isinstance(value, n.Table) for node in indexed_assignments for value in node.values):
            return 'STORE_SCOPE'
        if any(type(target).__name__ == 'Index' and getattr(target.idx, 'n', None) == 1
               for node in indexed_assignments for target in node.targets):
            return 'SET_NAME' if 'gt(' in text else 'STORE_NAME'
        return 'TABLE_SET'

    if len(pushes) > 1:
        if all(type(item).__name__ == 'Index' for item in pushes) and any(
                isinstance(node, n.If) for node in nodes):
            return 'LOAD_NAME'
        return 'SWAP' if len(pushes) == 2 and all(type(item).__name__ == 'Name' for item in pushes) else 'PUSH_MULTIPLE'
    if _all_matching(pushes, lambda item: type(item).__name__ in {'ULNotOp', 'NotOp'}):
        return 'NOT'
    if _all_matching(pushes, lambda item: type(item).__name__ in {'UMinusOp', 'UnaryMinusOp'}):
        return 'NEGATE'
    if _all_matching(pushes, lambda item: type(item).__name__ == 'Nil'):
        return 'PUSH_NIL'
    if _all_matching(pushes, lambda item: type(item).__name__ in {'TrueExpr', 'True'}):
        return 'PUSH_TRUE'
    if _all_matching(pushes, lambda item: type(item).__name__ in {'FalseExpr', 'False'}):
        return 'PUSH_FALSE'

    if pushes:
        if _all_matching(pushes, lambda item: isinstance(item, n.Table)):
            return 'NEW_TABLE'
        if _all_matching(pushes, lambda item: type(item).__name__ == 'Index'):
            if all(type(item.value).__name__ == 'Name' for item in pushes):
                if helpers.constant_pool and all(name(item.value) == helpers.constant_pool for item in pushes):
                    return 'LOAD_CONSTANT'
                return 'TABLE_GET'
            return 'INDEX_GET'
        if _all_matching(pushes, lambda item: type(item).__name__ in {'Call', 'Invoke'}):
            if any(helpers.peek and any(isinstance(child, n.Call) and name(child.func) == helpers.peek
                                        for child in walk(item)) for item in pushes):
                return 'STACK_PEEK'
            if any(helpers.pop and any(isinstance(child, n.Call) and name(child.func) == helpers.pop
                                       for child in walk(item)) for item in pushes):
                return 'PUSH_CALL_RESULT'
            return 'UNWRAP_TUPLE'
        if any(isinstance(item, n.Function) or type(item).__name__ == 'AnonymousFunction' for item in pushes):
            return 'CLOSURE'
        if all(type(item).__name__ in {'String', 'Number', 'TrueExpr', 'FalseExpr', 'Nil'} for item in pushes):
            return 'PUSH_LITERAL'
        if all(type(item).__name__ == 'Name' for item in pushes):
            return 'MOVE_OR_LOAD'

    if any('iterator' in source(node) and 'control' in source(node) for node in nodes):
        return 'ITERATOR_NEXT'
    if helpers.pop and any(isinstance(node, n.Call) and name(node.func) == helpers.pop for node in nodes):
        return 'POP'
    if helpers.peek and any(isinstance(node, n.Call) and name(node.func) == helpers.peek for node in nodes):
        return 'PEEK'

    if any(isinstance(node, n.Table) for node in nodes):
        return 'TABLE_OR_SCOPE'
    return 'UNCLASSIFIED'


def analyze_handler(body, helpers: HandlerHelpers):
    """Attach conservative stack and control-flow facts to a handler classification."""
    operation = classify(body, helpers)
    nodes = list(walk(body))
    pop_count = _effect_count(body, helpers.pop)
    push_count = _effect_count(body, helpers.push)
    operand_mode = None
    control_flow = 'fallthrough'
    branch_when = None

    if operation.endswith('_CONST'):
        expression = next((_expression(item)[0] for item in _push_expressions(body, helpers)
                           if _expression(item)[1] is not None), None)
        operand_mode = _binary_operand_mode(body, expression, helpers) if expression else 'constant'
    elif operation in {'ADD', 'SUB', 'MUL', 'DIV', 'FLOOR_DIV', 'MOD', 'POW', 'CONCAT',
                       'EQ', 'NE', 'LT', 'LE', 'GT', 'GE'}:
        expression = next((_expression(item)[0] for item in _push_expressions(body, helpers)
                           if _expression(item)[1] is not None), None)
        operand_mode = _binary_operand_mode(body, expression, helpers) if expression else None
    elif operation in {'LOAD_CONSTANT'}:
        operand_mode = 'constant-pool'
    elif operation in {'LOAD_NAME', 'SET_NAME', 'GLOBAL_REFERENCE'}:
        operand_mode = 'name'
    elif operation == 'LOAD_CHILD_CLOSURE':
        operand_mode = 'child-prototype'
    elif operation == 'TABLE_GET':
        expression = _push_expressions(body, helpers)
        key = expression[0].idx if expression and type(expression[0]).__name__ == 'Index' else None
        if type(key).__name__ == 'Index' and name(key.value) == helpers.constant_pool:
            operand_mode = 'constant-key'
        elif helpers.operand and isinstance(key, n.Name) and name(key) == helpers.operand:
            operand_mode = 'immediate-key'
        else:
            operand_mode = 'stack-key'
    elif operation in {'TABLE_SET', 'TABLE_REFERENCE', 'INDEX_GET'}:
        operand_mode = 'table-key'
    elif operation in {'JUMP', 'CONDITIONAL_JUMP', 'ITERATOR_NEXT'}:
        operand_mode = 'branch-target'

    if operation == 'JUMP':
        control_flow = 'jump'
    elif operation == 'CONDITIONAL_JUMP':
        control_flow = 'conditional-branch'
        branch_when = _branch_condition(nodes, helpers)
    elif operation == 'ITERATOR_NEXT':
        control_flow = 'iterator-branch'
        branch_when = 'nil'
    elif operation.startswith('RETURN'):
        control_flow = 'return'
    elif operation == 'HANDLER_GUARD':
        control_flow = 'guard-return'

    # Dynamic stack counts are left unknown instead of guessed from one operand.
    stack_pop, stack_push = pop_count, push_count
    if operation in {'CALL', 'ASSIGN_REFERENCES'}:
        stack_pop = stack_push = None
    elif operation in {'PACK_STACK_RANGE', 'RETURN_RANGE'}:
        stack_pop = None
        stack_push = 0 if operation == 'RETURN_RANGE' else 1
    elif operation in {'LOAD_VARARGS', 'LOAD_VARARG', 'LOAD_CHILD_CLOSURE'}:
        stack_pop, stack_push = 0, 1
    elif operation == 'ITERATOR_NEXT':
        stack_pop, stack_push = 0, 1
    return HandlerSemantics(operation, operand_mode, stack_pop, stack_push,
                            control_flow, branch_when)


def bind_handlers(root, wrapper):
    """Attach a per-wrapper dispatch selector and conservative operation label."""
    helpers = _derive_helpers(wrapper)
    call_variant = call_modes(wrapper)
    # Handler bodies are shared. Operand-specific stack effects are applied below.
    by_selector = {}
    missing = set()
    for prototype in root.walk():
        for instruction in prototype.instructions:
            selector = (instruction.opcode + wrapper.dispatch_add) % wrapper.dispatch_modulus
            instruction.dispatch_selector = selector
            body = wrapper.handlers.get(selector)
            if body is None:
                missing.add(selector)
            else:
                if selector not in by_selector:
                    by_selector[selector] = analyze_handler(body, helpers)
                semantics = by_selector[selector]
                instruction.operation = semantics.operation
                instruction.operand_mode = semantics.operand_mode
                instruction.stack_pop = semantics.stack_pop
                instruction.stack_push = semantics.stack_push
                instruction.control_flow = semantics.control_flow
                instruction.branch_when = semantics.branch_when
                if instruction.operation == 'CALL':
                    instruction.stack_pop = 3 if instruction.opcode in call_variant['method'] else 2
                    instruction.stack_push = 1
                elif instruction.operation == 'ASSIGN_REFERENCES':
                    instruction.stack_pop = instruction.operand + 1
                    instruction.stack_push = 0
                elif instruction.operation == 'PACK_STACK_RANGE':
                    instruction.stack_pop = instruction.operand
                    instruction.stack_push = 1
                elif instruction.operation == 'RETURN_RANGE':
                    instruction.stack_pop = instruction.operand
                    instruction.stack_push = 0
    return sorted(missing)


def handler_text(wrapper, selector):
    body = wrapper.handlers.get(selector)
    return source(body) if body is not None else '<handler body not extracted>'
