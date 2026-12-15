"""Literal lifter, used by ``translator``.

Symbolically lifts straight-line prototypes (no loops, closures or iterators)
to plain Lua expressions. This keeps the reference translation readable where
it is easy to do so. Returns ``None`` for anything it cannot prove, and the
caller then uses value-flow lowering instead.
"""

from dataclasses import dataclass
import math
import re

from .errors import RecoveryError


@dataclass(frozen=True)
class Value:
    expression: str
    tuple_items: tuple['Value', ...] | None = None
    packed: bool = False
    reference: str | None = None


_BINARY = {
    'ADD': '+', 'SUB': '-', 'MUL': '*', 'DIV': '/', 'FLOOR_DIV': '//',
    'MOD': '%', 'POW': '^', 'CONCAT': '..', 'EQ': '==', 'NE': '~=',
    'LT': '<', 'LE': '<=', 'GT': '>', 'GE': '>=',
}


def _literal(value):
    if isinstance(value, bytes):
        escaped = []
        for byte in value:
            if 32 <= byte <= 126 and byte not in (34, 92):
                escaped.append(chr(byte))
            elif byte == 34:
                escaped.append('\\"')
            elif byte == 92:
                escaped.append('\\\\')
            else:
                escaped.append(f'\\{byte:03d}')
        return '"' + ''.join(escaped) + '"'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float) and math.isfinite(value):
        return repr(value)
    if value is None:
        return 'nil'
    raise RecoveryError(f'Cannot lift constant {value!r}')


def _identifier(prefix, value):
    clean = re.sub(r'[^A-Za-z0-9_]', '_', str(value))
    return f'__{prefix}_{clean}'


def _parameter_map(prototype):
    result = {}
    for value in prototype.parameters:
        try:
            key = int(value)
        except (TypeError, ValueError):
            continue
        result[key] = _identifier('arg', key)
    return result


def _pack_arguments(value):
    if value.tuple_items is not None:
        values = list(value.tuple_items)
        if values and values[-1].packed:
            return [item.expression for item in values[:-1]] + [
                f'__unpack({values[-1].expression}, 1, {values[-1].expression}.n)'
            ]
        return [item.expression for item in values]
    if value.packed:
        return [f'__unpack({value.expression}, 1, {value.expression}.n)']
    return [value.expression]


def _pack_expression(values):
    if values and values[-1].packed:
        arguments = [item.expression for item in values[:-1]]
        arguments.append(f'__unpack({values[-1].expression}, 1, {values[-1].expression}.n)')
    else:
        arguments = [item.expression for item in values]
    return '__pack(' + ', '.join(arguments) + ')'


def lift_prototype(prototype, prototype_names=None, *, method_opcodes=(), multret_opcodes=()):
    """Recover a readable Lua function for an acyclic, fully supported value flow.

    ``None`` means control flow or a VM effect still needs the low-level emitter.
    It never means that instructions were silently omitted.
    """
    prototype_names = prototype_names or {}
    by_pc = {instruction.pc: instruction for instruction in prototype.instructions}
    if prototype.entry not in by_pc:
        return None

    parameters = _parameter_map(prototype)
    parameter_order = []
    for index, value in enumerate(prototype.parameters, 1):
        try:
            parameter_order.append(_identifier('arg', int(value)))
        except (TypeError, ValueError):
            parameter_order.append(_identifier('arg', index))

    stack: list[Value] = []
    statements: list[str] = []
    locals_by_key = {}
    visited = set()
    pc = prototype.entry
    temp_id = 0

    def pop():
        if not stack:
            raise RecoveryError('symbolic stack underflow')
        return stack.pop()

    def bind(expression, *, tuple_items=None, packed=False, reference=None):
        nonlocal temp_id
        name = f'__v{temp_id}'
        temp_id += 1
        statements.append(f'local {name} = {expression}')
        return Value(name, tuple_items, packed, reference)

    def key_name(key):
        if key in parameters:
            return parameters[key]
        if key in locals_by_key:
            return locals_by_key[key]
        return None

    def return_expression(values):
        if not values:
            return 'return'
        tail = values[-1]
        prefix = [value.expression for value in values[:-1]]
        if tail.packed:
            prefix.append(f'__unpack({tail.expression}, 1, {tail.expression}.n)')
        elif tail.tuple_items is not None:
            prefix.extend(value.expression for value in tail.tuple_items)
        else:
            prefix.append(tail.expression)
        return 'return ' + ', '.join(prefix)

    try:
        while pc in by_pc and pc not in visited:
            visited.add(pc)
            instruction = by_pc[pc]
            pc = instruction.next_pc
            op, operand = instruction.operation, instruction.operand
            if op in {'LOAD_CONSTANT', 'PUSH_LITERAL', 'LOAD_NAME', 'TABLE_GET',
                      'GLOBAL_REFERENCE', 'STORE_LOCAL', 'MARK_LOCAL', 'SET_NAME',
                      'STORE_NAME', 'LOAD_REFERENCE', 'MARK_CAPTURED'} or (
                          op.endswith('_CONST') and op[:-6] in _BINARY
                      ):
                if operand < 0 or operand >= len(prototype.constants):
                    return None
                constant = prototype.constants[operand]
            else:
                constant = None

            if op == 'HANDLER_GUARD':
                continue
            if op == 'PUSH_NIL':
                stack.append(bind('nil'))
            elif op == 'PUSH_TRUE':
                stack.append(bind('true'))
            elif op == 'PUSH_FALSE':
                stack.append(bind('false'))
            elif op in {'LOAD_CONSTANT', 'PUSH_LITERAL'}:
                stack.append(bind(_literal(constant)))
            elif op == 'LOAD_NAME':
                local_name = key_name(constant)
                if local_name is None:
                    if not isinstance(constant, bytes):
                        return None
                    expression = f'__environment[{_literal(constant)}]'
                else:
                    expression = local_name
                stack.append(bind(expression))
            elif op == 'NEW_TABLE':
                stack.append(bind('{}'))
            elif op == 'TABLE_GET':
                if instruction.operand_mode == 'stack-key':
                    key = pop().expression
                elif instruction.operand_mode == 'constant-key':
                    key = _literal(constant)
                elif instruction.operand_mode == 'immediate-key':
                    key = str(operand)
                else:
                    return None
                table_value = pop().expression
                stack.append(bind(f'{table_value}[{key}]'))
            elif op in _BINARY or op.endswith('_CONST') and op[:-6] in _BINARY:
                operator = _BINARY[op[:-6] if op.endswith('_CONST') else op]
                if op.endswith('_CONST'):
                    stack_value = pop().expression
                    literal = _literal(constant)
                    if instruction.operand_mode == 'stack-constant-left':
                        left, right = literal, stack_value
                    else:
                        left, right = stack_value, literal
                else:
                    right, left = pop().expression, pop().expression
                expression = (f'math.floor(({left}) / ({right}))' if operator == '//'
                              else f'(({left}) {operator} ({right}))')
                stack.append(bind(expression))
            elif op == 'NEGATE':
                stack.append(bind(f'(-{pop().expression})'))
            elif op == 'NOT':
                stack.append(bind(f'(not {pop().expression})'))
            elif op == 'LENGTH':
                stack.append(bind(f'#{pop().expression}'))
            elif op == 'SWAP':
                first, second = pop(), pop()
                stack.extend((bind(first.expression), bind(second.expression)))
            elif op == 'POP':
                pop()
            elif op == 'STACK_PEEK':
                stack.append(bind(stack[-1].expression))
            elif op == 'PACK_STACK_RANGE':
                if operand > len(stack):
                    return None
                values = [pop() for _ in range(operand)][::-1]
                expression = _pack_expression(values)
                stack.append(bind(expression, tuple_items=tuple(values), packed=True))
            elif op == 'UNWRAP_TUPLE':
                value = pop()
                if value.tuple_items is not None and value.tuple_items:
                    stack.append(value.tuple_items[0])
                elif value.packed:
                    stack.append(bind(f'{value.expression}[1]'))
                else:
                    stack.append(value)
            elif op in {'CLOSURE', 'LOAD_CHILD_CLOSURE'}:
                child_name = prototype_names.get(f'{prototype.identifier}.{operand}')
                if child_name is None:
                    return None
                stack.append(bind(child_name))
            elif op == 'CALL':
                arguments = pop()
                if arguments.tuple_items is None and not arguments.packed:
                    return None
                is_method = instruction.opcode in method_opcodes
                self_value = pop() if is_method else None
                function = pop()
                args = _pack_arguments(arguments)
                if is_method:
                    args.insert(0, self_value.expression)
                call = f'{function.expression}({", ".join(args)})'
                if instruction.opcode in multret_opcodes:
                    stack.append(bind(f'__pack({call})', packed=True))
                else:
                    stack.append(bind(call))
            elif op in {'STORE_LOCAL', 'MARK_LOCAL'}:
                value = pop()
                local_name = locals_by_key.get(constant)
                if local_name is None:
                    local_name = _identifier('local', constant)
                    locals_by_key[constant] = local_name
                    statements.append(f'local {local_name} = {value.expression}')
                else:
                    statements.append(f'{local_name} = {value.expression}')
            elif op in {'SET_NAME', 'STORE_NAME'}:
                value = pop()
                local_name = key_name(constant)
                if local_name is None:
                    if not isinstance(constant, bytes):
                        return None
                    statements.append(f'__environment[{_literal(constant)}] = {value.expression}')
                else:
                    statements.append(f'{local_name} = {value.expression}')
            elif op == 'TABLE_SET':
                value, key, table_value = pop(), pop(), pop()
                statements.append(f'{table_value.expression}[{key.expression}] = {value.expression}')
            elif op == 'TABLE_SET_RANGE':
                value, first, table_value = pop(), pop(), pop()
                if value.tuple_items is not None:
                    for index, item in enumerate(value.tuple_items, 0):
                        statements.append(
                            f'{table_value.expression}[{first.expression} + {index}] = {item.expression}'
                        )
                elif value.packed:
                    statements.append(
                        f'for __i = 1, {value.expression}.n do '
                        f'{table_value.expression}[{first.expression} + __i - 1] = '
                        f'{value.expression}[__i] end'
                    )
                else:
                    statements.append(f'{table_value.expression}[{first.expression}] = {value.expression}')
            elif op == 'GLOBAL_REFERENCE':
                local_name = key_name(constant)
                if local_name is not None:
                    stack.append(bind(local_name, reference=local_name))
                elif isinstance(constant, bytes):
                    target = f'__environment[{_literal(constant)}]'
                    stack.append(bind(target, reference=target))
                else:
                    return None
            elif op == 'TABLE_REFERENCE':
                key, table_value = pop(), pop()
                reference = f'{table_value.expression}[{key.expression}]'
                stack.append(bind(reference, reference=reference))
            elif op == 'LOAD_REFERENCE':
                reference = pop()
                if reference.reference is None:
                    return None
                stack.append(bind(reference.reference))
            elif op == 'ASSIGN_REFERENCES':
                values = pop()
                if values.tuple_items is None or operand > len(stack):
                    return None
                references = [pop() for _ in range(operand)][::-1]
                for index, reference in enumerate(references):
                    if reference.reference is None:
                        return None
                    value = (values.tuple_items[index].expression
                             if index < len(values.tuple_items) else 'nil')
                    statements.append(f'{reference.reference} = {value}')
            elif op == 'MARK_CAPTURED':
                return None
            elif op in {'SCOPE_ENTER', 'SCOPE_LEAVE'}:
                pass
            elif op == 'JUMP':
                pc = operand
            elif op == 'RETURN_RANGE':
                if operand > len(stack):
                    return None
                values = [pop() for _ in range(operand)][::-1]
                statements.append(return_expression(values))
                break
            elif op == 'RETURN_EMPTY':
                statements.append('return')
                break
            else:
                return None
        else:
            return None

        if pc in visited and not any(line.startswith('return') for line in statements):
            return None
    except (IndexError, RecoveryError, TypeError, ValueError):
        return None

    parameters_text = ', '.join(parameter_order)
    body = '\n'.join('    ' + line for line in statements)
    function_name = prototype_names.get(
        prototype.identifier, _identifier('proto', prototype.identifier)
    )
    return f'local function {function_name}({parameters_text})\n{body}\nend'
