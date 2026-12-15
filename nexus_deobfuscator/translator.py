"""Literal translator: the verification reference.

Translates every recovered VM instruction into Lua almost mechanically,
keeping explicit VM scopes, value packs and PC labels with ``goto``. The output
is ugly on purpose: it stays close to the bytecode so that it can serve as the
reference the structured decompiler is checked against (``--low-level``).

Straight-line prototypes go through ``lifter``. Everything else goes
through ``valueflow``, with a stack-machine emitter as a last resort.

Input:  the prototype tree and ``Wrapper``.
Output: a Lua chunk that returns the program's results as a value pack.
"""

import math
import re

from .errors import RecoveryError
from .lifter import lift_prototype
from .handlers import bind_handlers, call_modes
from .valueflow import emit_valueflow
from .stack import analyze_stack


_BINARY = {
    'ADD': '+', 'SUB': '-', 'MUL': '*', 'DIV': '/', 'FLOOR_DIV': '//',
    'MOD': '%', 'POW': '^', 'CONCAT': '..', 'EQ': '==', 'NE': '~=',
    'LT': '<', 'LE': '<=', 'GT': '>', 'GE': '>=', 'AND': 'and', 'OR': 'or',
}


def _identifier(value):
    cleaned = re.sub(r'[^A-Za-z0-9_]', '_', str(value))
    if not cleaned or cleaned[0].isdigit():
        cleaned = '_' + cleaned
    return '__proto_' + cleaned


def _lua_string(value):
    if isinstance(value, str):
        value = value.encode('utf-8')
    if not isinstance(value, bytes):
        raise RecoveryError(f'Unsupported Lua string constant: {type(value).__name__}')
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


def _lua_value(value):
    if isinstance(value, bytes):
        return _lua_string(value)
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float) and math.isfinite(value):
        return repr(value)
    if value is None:
        return 'nil'
    raise RecoveryError(f'Unsupported Lua constant: {value!r}')


def _scope_key(value):
    if isinstance(value, bytes):
        try:
            return str(int(value.decode('ascii')))
        except (UnicodeDecodeError, ValueError):
            pass
    return _lua_value(value)


_RUNTIME = r'''local __tag = {}
local __unpack = table.unpack or unpack
local __environment
if type(getfenv) == "function" then
    local __ok, __value = pcall(getfenv, 0)
    if __ok and type(__value) == "table" then __environment = __value end
end
__environment = __environment or _ENV or _G

local function __pack(...)
    return {n=select("#", ...), tag=__tag, ...}
end

local function __is_pack(value)
    return type(value) == "table" and rawget(value, "tag") == __tag
end

local function __adjust_pack(values, count)
    local tail = values[count]
    if count > 0 and __is_pack(tail) then
        values[count] = nil
        for index = 1, tail.n do
            values[count + index - 1] = tail[index]
        end
        count = count + tail.n - 1
    end
    values.n = count
    values.tag = __tag
    return values
end

local function __pack_stack(stack, top, count)
    local values = {}
    for index = count, 1, -1 do
        values[index] = stack[top]
        stack[top] = nil
        top = top - 1
    end
    return __adjust_pack(values, count), top
end

local function __first(value)
    return __is_pack(value) and value[1] or value
end

local function __new_scope(parent)
    return {parent=parent, values={}}
end

local function __cell(scope, key)
    if type(key) == "number" then
        local depth = math.floor(key / 2147483648)
        local index = key % 2147483648
        for _ = 1, depth do
            if not scope then return nil end
            scope = scope.parent
        end
        return scope and scope.values[index] or nil
    end
    while scope do
        local cell = scope.values[key]
        if cell ~= nil then return cell end
        scope = scope.parent
    end
    return nil
end

local function __get_name(scope, key)
    local cell = __cell(scope, key)
    if cell then return cell[1] end
    return __environment[key]
end

local function __set_name(scope, key, value)
    local cell = __cell(scope, key)
    if cell then cell[1] = value else __environment[key] = value end
end

'''


def _label(prototype, pc, count):
    if pc == count:
        return f'__end_{prototype}'
    return f'__pc_{prototype}_{pc}'


def _emit_instruction(proto, instruction, child_names, call_mode):
    op, operand, opcode = instruction.operation, instruction.operand, instruction.opcode
    values = proto.constants
    p = proto.identifier.replace('.', '_')
    needs_constant = (op in {'LOAD_CONSTANT', 'PUSH_LITERAL', 'LOAD_NAME', 'TABLE_GET',
                             'GLOBAL_REFERENCE', 'STORE_LOCAL', 'MARK_LOCAL', 'SET_NAME',
                             'STORE_NAME', 'LOAD_REFERENCE', 'MARK_CAPTURED'}
                      or op.endswith('_CONST') and op[:-6] in _BINARY)
    if needs_constant and not 0 <= operand < len(values):
        raise RecoveryError(f'{proto.identifier} PC {instruction.pc}: constant index {operand} is invalid')
    constant = values[operand] if needs_constant else None
    code = []

    if op == 'HANDLER_GUARD':
        raise RecoveryError(f'{proto.identifier} PC {instruction.pc}: guard handler is not executable bytecode')
    elif op == 'PUSH_NIL':
        code.append('__push(nil)')
    elif op == 'PUSH_TRUE':
        code.append('__push(true)')
    elif op == 'PUSH_FALSE':
        code.append('__push(false)')
    elif op in {'LOAD_CONSTANT', 'PUSH_LITERAL'}:
        code.append(f'__push({_lua_value(constant)})')
    elif op == 'LOAD_NAME':
        code.append(f'__push(__get_name(__scope, {_lua_value(constant)}))')
    elif op in {'CLOSURE', 'LOAD_CHILD_CLOSURE'}:
        if operand < 0 or operand >= len(proto.children):
            raise RecoveryError(f'{proto.identifier} PC {instruction.pc}: child index {operand} is invalid')
        child_name = child_names[proto.children[operand].identifier]
        code.append(
            f'local __captured_scope = __scope\n'
            f'__push(function(...) local __r = {child_name}(__captured_scope, __pack(...)); return __unpack(__r, 1, __r.n) end)'
        )
    elif op == 'LOAD_VARARG':
        code.append(f'__push(__args[{len(proto.parameters) + 1}])')
    elif op == 'LOAD_VARARGS':
        count = f'math.max(0, __args.n - {len(proto.parameters)})'
        code.append(f'local __varargs = {{n={count}, tag=__tag}}')
        code.append(f'for __i = 1, __varargs.n do __varargs[__i] = __args[{len(proto.parameters)} + __i] end')
        code.append('__push(__varargs)')
    elif op == 'NEW_TABLE':
        code.append('__push({})')
    elif op == 'POP':
        code.append('__pop()')
    elif op == 'STACK_PEEK':
        code.append('__push(__peek())')
    elif op == 'SWAP':
        code.extend(['local __a = __pop()', 'local __b = __pop()', '__push(__a)', '__push(__b)'])
    elif op == 'PACK_STACK_RANGE':
        code.extend(['local __pack_value', '__pack_value, __sp = __pack_stack(__stack, __sp, ' + str(operand) + ')',
                     '__push(__pack_value)'])
    elif op == 'UNWRAP_TUPLE':
        code.append('__push(__first(__pop()))')
    elif op == 'TABLE_GET':
        if instruction.operand_mode == 'stack-key':
            code.extend(['local __key = __pop()', 'local __table = __pop()', '__push(__table[__key])'])
        elif instruction.operand_mode == 'constant-key':
            code.extend(['local __table = __pop()', f'__push(__table[{_lua_value(constant)}])'])
        elif instruction.operand_mode == 'immediate-key':
            code.extend(['local __table = __pop()', f'__push(__table[{operand}])'])
        else:
            raise RecoveryError(f'{proto.identifier} PC {instruction.pc}: unknown TABLE_GET key mode')
    elif op == 'TABLE_SET':
        code.extend(['local __value = __pop()', 'local __key = __pop()', 'local __table = __pop()',
                     '__table[__key] = __value'])
    elif op == 'TABLE_SET_RANGE':
        code.extend(['local __values = __pop()', 'local __first = __pop()', 'local __table = __pop()',
                     'if __is_pack(__values) then',
                     '    for __i = 1, __values.n do __table[__first + __i - 1] = __values[__i] end',
                     'else', '    __table[__first] = __values', 'end'])
    elif op == 'SCOPE_ENTER':
        code.append('__scope = __new_scope(__scope)')
    elif op == 'SCOPE_LEAVE':
        code.append('__scope = __scope.parent')
    elif op in {'STORE_LOCAL', 'MARK_LOCAL'}:
        flag = ', true' if op == 'MARK_LOCAL' else ''
        code.append(f'__scope.values[{_lua_value(constant)}] = {{__pop(){flag}}}')
    elif op == 'MARK_CAPTURED':
        code.extend([f'local __cell = __cell(__scope, {_lua_value(constant)})',
                     'if not __cell then error("captured local cell missing") end', '__cell[2] = true'])
    elif op in {'SET_NAME', 'STORE_NAME'}:
        code.append(f'__set_name(__scope, {_lua_value(constant)}, __pop())')
    elif op == 'GLOBAL_REFERENCE':
        code.append(f'__push({{mode=1, name={_lua_value(constant)}}})')
    elif op == 'TABLE_REFERENCE':
        code.extend(['local __key = __pop()', 'local __table = __pop()',
                     '__push({mode=2, key=__key, tbl=__table})'])
    elif op == 'LOAD_REFERENCE':
        code.extend(['local __reference = __pop()',
                     'if __reference.mode == 1 then',
                     '    __push(__get_name(__scope, __reference.name))',
                     'else', '    __push(__reference.tbl[__reference.key])', 'end'])
    elif op == 'ASSIGN_REFERENCES':
        code.extend(['local __values = __pop()', 'local __references = {}',
                     f'for __i = {operand}, 1, -1 do __references[__i] = __pop() end',
                     f'for __i = 1, {operand} do',
                     '    local __reference = __references[__i]',
                     '    local __value = __values[__i]',
                     '    if __reference.mode == 1 then __set_name(__scope, __reference.name, __value)',
                     '    else __reference.tbl[__reference.key] = __value end', 'end'])
    elif op == 'ITERATOR_STATE':
        code.extend(['local __values = __pop()',
                     'if __values[1] == nil then error("invalid generic-for iterator") end',
                     '__push({iterator=__values[1], state=__values[2], control=__values[3], closer=__values[4]})'])
    elif op == 'ITERATOR_NEXT':
        target = _label(p, operand, len(proto.instructions))
        code.extend(['local __state = __peek()', 'local __iterator, __iterator_state = __state.iterator, __state.state',
                     'if type(__iterator) == "table" then',
                     '    local __mt = getmetatable(__iterator)',
                     '    local __custom = __mt and __mt.__iter',
                     '    if __custom then __iterator, __iterator_state = __custom(__iterator), nil',
                     '    else __iterator, __iterator_state = next, __iterator end', 'end',
                     'local __values = __pack(__iterator(__iterator_state, __state.control))',
                     f'if __values[1] == nil then goto {target} end',
                     '__state.control = __values[1]', '__push(__values)'])
    elif op == 'CALL':
        code.append('local __arguments = __pop()')
        if opcode in call_mode['method']:
            code.extend(['local __self = __pop()', 'local __function = __pop()',
                         'for __i = __arguments.n, 1, -1 do __arguments[__i + 1] = __arguments[__i] end',
                         '__arguments[1] = __self', '__arguments.n = __arguments.n + 1'])
        else:
            code.append('local __function = __pop()')
        invocation = '__function(__unpack(__arguments, 1, __arguments.n))'
        if opcode in call_mode['multret']:
            code.append(f'__push(__pack({invocation}))')
        else:
            code.append(f'__push({invocation})')
    elif op in {'NEGATE', 'NOT', 'LENGTH'}:
        operand_expr = '__pop()'
        expression = {'NEGATE': f'-{operand_expr}', 'NOT': f'not {operand_expr}',
                      'LENGTH': f'#{operand_expr}'}[op]
        code.append(f'__push({expression})')
    elif op in _BINARY or op.endswith('_CONST') and op[:-6] in _BINARY:
        base_op = op[:-6] if op.endswith('_CONST') else op
        operator = _BINARY[base_op]
        if op.endswith('_CONST'):
            constant_value = _lua_value(constant)
            if instruction.operand_mode == 'stack-constant-left':
                left, right = constant_value, '__pop()'
            else:
                left, right = '__pop()', constant_value
            code.extend(['local __value = ' + right, f'__push(({left}) {operator} (__value))'])
        else:
            code.extend(['local __right = __pop()', 'local __left = __pop()',
                         f'__push(__left {operator} __right)'])
    elif op == 'CONDITIONAL_JUMP':
        branch = instruction.branch_when
        if branch == 'true':
            condition = '__condition'
        elif branch == 'false':
            condition = 'not __condition'
        elif branch == 'nil':
            condition = '__condition == nil'
        elif branch == 'not-nil':
            condition = '__condition ~= nil'
        else:
            raise RecoveryError(f'{proto.identifier} PC {instruction.pc}: unknown branch polarity {branch!r}')
        code.extend(['local __condition = __pop()',
                     f'if {condition} then goto {_label(p, operand, len(proto.instructions))} end'])
    elif op == 'JUMP':
        code.append(f'goto {_label(p, operand, len(proto.instructions))}')
    elif op == 'RETURN_RANGE':
        code.extend(['local __results', '__results, __sp = __pack_stack(__stack, __sp, ' + str(operand) + ')',
                     'return __results'])
    elif op == 'RETURN_EMPTY':
        code.append('return __pack()')
    elif op in {'PUSH_MULTIPLE', 'MOVE_OR_LOAD', 'INDEX_GET', 'PUSH_CALL_RESULT', 'PEEK',
                'REFERENCE_DESCRIPTOR', 'STORE_SCOPE', 'TABLE_OR_SCOPE', 'UNCLASSIFIED'}:
        raise RecoveryError(f'{proto.identifier} PC {instruction.pc}: unresolved handler classification {op}')
    else:
        raise RecoveryError(f'{proto.identifier} PC {instruction.pc}: unsupported operation {op!r}')

    return code


def _emit_prototype(proto, child_names, call_mode, stack_report):
    safe = proto.identifier.replace('.', '_')
    name = _identifier(proto.identifier)
    if not any(instruction.operation in {'CLOSURE', 'LOAD_CHILD_CLOSURE', 'ITERATOR_STATE',
                                         'ITERATOR_NEXT', 'MARK_CAPTURED', 'LOAD_VARARGS',
                                         'LOAD_VARARG'}
               for instruction in proto.instructions):
        lifted_name = '__lifted_' + safe
        lifted = lift_prototype(
            proto, {proto.identifier: lifted_name},
            method_opcodes=call_mode['method'], multret_opcodes=call_mode['multret'],
        )
        if lifted is not None:
            lifted = lifted.replace(f'local function {name}(',
                                    f'local function {lifted_name}(', 1)
            return '\n'.join([
                f'-- prototype {proto.identifier}: lifted to straight-line Lua expressions',
                lifted,
                f'{name} = function(__parent_scope, __args)',
                f'    return __pack({lifted_name}(__unpack(__args, 1, __args.n)))',
                'end',
            ])

    valueflow = emit_valueflow(proto, child_names, call_mode, stack_report)
    if valueflow is not None:
        return valueflow

    lines = [f'-- prototype {proto.identifier}: {len(proto.instructions)} recovered instructions',
             f'{name} = function(__parent_scope, __args)',
             '    local __scope = __new_scope(__parent_scope)',
             '    local __stack, __sp = {}, 0',
             '    local function __push(value) __sp = __sp + 1; __stack[__sp] = value end',
             '    local function __pop() local value = __stack[__sp]; __stack[__sp] = nil; __sp = __sp - 1; return value end',
             '    local function __peek() return __stack[__sp] end']
    for index, parameter in enumerate(proto.parameters, 1):
        key = _scope_key(parameter)
        lines.append(f'    __scope.values[{key}] = {{__args[{index}]}}')
    lines.append(f'    goto {_label(safe, proto.entry, len(proto.instructions))}')

    for instruction in sorted(proto.instructions, key=lambda item: item.pc):
        lines.append(f'    ::{_label(safe, instruction.pc, len(proto.instructions))}::')
        lines.append('    do')
        emitted = _emit_instruction(proto, instruction, child_names, call_mode)
        lines.extend('        ' + line for chunk in emitted for line in chunk.splitlines())
        if instruction.operation in {'CONDITIONAL_JUMP', 'ITERATOR_NEXT'}:
            lines.append(f'        goto {_label(safe, instruction.next_pc, len(proto.instructions))}')
        elif instruction.operation != 'JUMP' and not instruction.operation.startswith('RETURN'):
            lines.append(f'        goto {_label(safe, instruction.next_pc, len(proto.instructions))}')
        lines.append('    end')

    lines.extend([f'    ::{_label(safe, len(proto.instructions), len(proto.instructions))}::',
                  '    return __pack()', 'end'])
    return '\n'.join(lines)


def render_lua(root, wrapper):
    """Emit a static Lua translation with one function and explicit edges per prototype."""
    missing = bind_handlers(root, wrapper)
    if missing:
        raise RecoveryError(f'Cannot emit source: missing handler selectors {missing}')

    for prototype in root.walk():
        pcs = {instruction.pc for instruction in prototype.instructions}
        for instruction in prototype.instructions:
            targets = [instruction.next_pc]
            if instruction.control_flow in {'jump', 'conditional-branch', 'iterator-branch'}:
                targets.append(instruction.operand)
            for target in targets:
                if target != len(prototype.instructions) and target not in pcs:
                    raise RecoveryError(
                        f'{prototype.identifier} PC {instruction.pc}: invalid control target {target}'
                    )
        if prototype.child_errors:
            raise RecoveryError(f'{prototype.identifier}: incomplete child data cannot be emitted')
        if len(prototype.section_checksums) != 5 or any(
                not report['valid'] for report in prototype.section_checksums.values()):
            raise RecoveryError(f'{prototype.identifier}: source emission requires five valid sections')
        if prototype.entry < 0 or prototype.entry > len(prototype.instructions):
            raise RecoveryError(f'{prototype.identifier}: entry PC is outside its instruction range')

    prototypes = list(root.walk())
    names = {prototype.identifier: _identifier(prototype.identifier) for prototype in prototypes}
    call_mode = call_modes(wrapper)
    lines = [
        '-- Generated Lua source; static per-prototype translation of validated VM instructions.',
        f'-- Wrapper SHA-256: {wrapper.source_hash}',
        f'-- Wrapper signature: {wrapper.signature.decode("ascii", errors="replace")}',
        '-- Local names erased by the wrapper are replaced by stable prototype and scope keys.',
        _RUNTIME,
        'local ' + ', '.join(names[prototype.identifier] for prototype in prototypes),
    ]
    for prototype in prototypes:
        lines.append(_emit_prototype(prototype, names, call_mode, analyze_stack(prototype)))
    root_name = names[root.identifier]
    lines.append(f'return {root_name}(nil, __pack(...))')
    return '\n\n'.join(lines) + '\n'
