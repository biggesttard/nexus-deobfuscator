"""Literal value-flow lowering, used by ``translator``.

Lowers stack slots to Lua temporaries one instruction at a time, keeping VM
scope cells, value packs and multi-return adjustment explicit. It structures
acyclic branches as ``if``/``else`` and leaves cycles as labels.

Closures capture the VM scope at creation time and return their values
unpacked, exactly like the real VM.
"""

import math

from .errors import RecoveryError


_BINARY = {
    'ADD': '+', 'SUB': '-', 'MUL': '*', 'DIV': '/', 'FLOOR_DIV': '//',
    'MOD': '%', 'POW': '^', 'CONCAT': '..', 'EQ': '==', 'NE': '~=',
    'LT': '<', 'LE': '<=', 'GT': '>', 'GE': '>=', 'AND': 'and', 'OR': 'or',
}


def _lua_value(value):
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
    if isinstance(value, (int, float)) and math.isfinite(value):
        return repr(value) if isinstance(value, float) else str(value)
    if value is None:
        return 'nil'
    raise RecoveryError(f'Unsupported Lua value: {value!r}')


def _scope_key(value):
    if isinstance(value, bytes):
        try:
            return str(int(value.decode('ascii')))
        except (UnicodeDecodeError, ValueError):
            pass
    return _lua_value(value)


def _label(prototype, pc, count):
    return f'__end_{prototype}' if pc == count else f'__pc_{prototype}_{pc}'


def _state_table(values):
    if not values:
        return '{}'
    return '{' + ', '.join(f'[{index}]={value}'
                           for index, value in enumerate(values, 1)) + '}'


class _Plan:
    def __init__(self, instruction, body, stack, kind='normal', *,
                 branch_test=None, taken_stack=None, fall_stack=None):
        self.instruction = instruction
        self.body = body
        self.stack = stack
        self.kind = kind
        self.branch_test = branch_test
        self.taken_stack = taken_stack
        self.fall_stack = fall_stack


def _make_plan(proto, instruction, height, call_modes, names=None):
    pc, op, operand = instruction.pc, instruction.operation, instruction.operand
    body = []
    state = [f'__s{index}' for index in range(1, height + 1)]

    def pop():
        if not state:
            raise RecoveryError(f'{proto.identifier} PC {pc}: stack underflow')
        return state.pop()

    def push(expression):
        slot = f'__s{len(state) + 1}'
        body.append(f'{slot} = {expression}')
        state.append(slot)

    def constant():
        if operand < 0 or operand >= len(proto.constants):
            raise RecoveryError(f'{proto.identifier} PC {pc}: invalid constant index {operand}')
        return _lua_value(proto.constants[operand])

    if op == 'HANDLER_GUARD':
        raise RecoveryError(f'{proto.identifier} PC {pc}: guard handler is not executable bytecode')
    elif op == 'PUSH_NIL':
        push('nil')
    elif op == 'PUSH_TRUE':
        push('true')
    elif op == 'PUSH_FALSE':
        push('false')
    elif op in {'LOAD_CONSTANT', 'PUSH_LITERAL'}:
        push(constant())
    elif op == 'LOAD_NAME':
        push(f'__get_name(__scope, {constant()})')
    elif op in {'CLOSURE', 'LOAD_CHILD_CLOSURE'}:
        if operand < 0 or operand >= len(proto.children):
            raise RecoveryError(f'{proto.identifier} PC {pc}: invalid child index {operand}')
        child_id = proto.children[operand].identifier
        child = names[child_id] if names and child_id in names else \
            '__proto_' + ('_' + child_id.replace('.', '_') if child_id[:1].isdigit() else child_id.replace('.', '_'))
        # Capture the scope when the closure is created, exactly like the VM handler.
        push(f'(function(__captured) return function(...) local __r = {child}(__captured, __pack(...)); return __unpack(__r, 1, __r.n) end end)(__scope)')
    elif op == 'LOAD_VARARG':
        push(f'__args[{len(proto.parameters) + 1}]')
    elif op == 'LOAD_VARARGS':
        push(f'__pack(__unpack(__args, {len(proto.parameters) + 1}, __args.n))')
    elif op == 'NEW_TABLE':
        push('{}')
    elif op == 'POP':
        pop()
    elif op == 'STACK_PEEK':
        if not state:
            raise RecoveryError(f'{proto.identifier} PC {pc}: STACK_PEEK on an empty stack')
        push(state[-1])
    elif op == 'SWAP':
        pop()
        pop()
        first, second = f'__s{len(state) + 1}', f'__s{len(state) + 2}'
        body.append(f'{first}, {second} = {second}, {first}')
        state.extend((first, second))
    elif op == 'PACK_STACK_RANGE':
        if operand > len(state):
            raise RecoveryError(f'{proto.identifier} PC {pc}: PACK_STACK_RANGE underflow')
        values = [pop() for _ in range(operand)][::-1]
        push(f'__adjust_pack(__pack({", ".join(values)}), {operand})')
    elif op == 'UNWRAP_TUPLE':
        push(f'__first({pop()})')
    elif op == 'TABLE_GET':
        if instruction.operand_mode == 'stack-key':
            key, table_value = pop(), pop()
        elif instruction.operand_mode == 'constant-key':
            key, table_value = constant(), pop()
        elif instruction.operand_mode == 'immediate-key':
            key, table_value = str(operand), pop()
        else:
            raise RecoveryError(f'{proto.identifier} PC {pc}: unknown TABLE_GET key mode')
        push(f'{table_value}[{key}]')
    elif op == 'TABLE_SET':
        value, key, table_value = pop(), pop(), pop()
        body.append(f'{table_value}[{key}] = {value}')
    elif op == 'TABLE_SET_RANGE':
        value, first, table_value = pop(), pop(), pop()
        body.extend([f'local __range = {value}', f'local __first = {first}',
                     f'local __table = {table_value}',
                     'if __is_pack(__range) then',
                     '    for __index = 1, __range.n do __table[__first + __index - 1] = __range[__index] end',
                     'else', '    __table[__first] = __range', 'end'])
    elif op in {'SCOPE_ENTER', 'SCOPE_LEAVE'}:
        body.append('__scope = __new_scope(__scope)' if op == 'SCOPE_ENTER'
                    else '__scope = __scope.parent')
    elif op in {'STORE_LOCAL', 'MARK_LOCAL'}:
        value = pop()
        key = constant()
        flag = ', true' if op == 'MARK_LOCAL' else ''
        body.append(f'__scope.values[{key}] = {{{value}{flag}}}')
    elif op == 'MARK_CAPTURED':
        key = constant()
        body.extend([f'local __cell = __cell(__scope, {key})',
                     'if not __cell then error("captured local cell missing") end', '__cell[2] = true'])
    elif op in {'SET_NAME', 'STORE_NAME'}:
        body.append(f'__set_name(__scope, {constant()}, {pop()})')
    elif op == 'GLOBAL_REFERENCE':
        push(f'{{mode=1, name={constant()}}}')
    elif op == 'TABLE_REFERENCE':
        key, table_value = pop(), pop()
        push(f'{{mode=2, key={key}, tbl={table_value}}}')
    elif op == 'LOAD_REFERENCE':
        reference = pop()
        target = f'__s{len(state) + 1}'
        body.extend([f'local __reference = {reference}',
                     f'if __reference.mode == 1 then {target} = __get_name(__scope, __reference.name)',
                     f'else {target} = __reference.tbl[__reference.key] end'])
        state.append(target)
    elif op == 'ASSIGN_REFERENCES':
        values = pop()
        references = [pop() for _ in range(operand)][::-1]
        body.extend([f'local __refs = {_state_table(references)}',
                     f'local __values = {values}', f'for __index = 1, {operand} do',
                     '    local __reference = __refs[__index]',
                     '    local __value = __values[__index]',
                     '    if __reference.mode == 1 then __set_name(__scope, __reference.name, __value)',
                     '    else __reference.tbl[__reference.key] = __value end', 'end'])
    elif op == 'ITERATOR_STATE':
        values = pop()
        push(f'{{iterator={values}[1], state={values}[2], control={values}[3], closer={values}[4]}}')
    elif op == 'ITERATOR_NEXT':
        if not state:
            raise RecoveryError(f'{proto.identifier} PC {pc}: iterator state is missing')
        iterator_state = state[-1]
        body.extend([f'local __iterator_state = {iterator_state}',
                     'local __iterator, __state = __iterator_state.iterator, __iterator_state.state',
                     'if type(__iterator) == "table" then',
                     '    local __mt = getmetatable(__iterator)',
                     '    local __custom = __mt and __mt.__iter',
                     '    if __custom then __iterator, __state = __custom(__iterator), nil',
                     '    else __iterator, __state = next, __iterator end', 'end',
                     'local __yielded = __pack(__iterator(__state, __iterator_state.control))'])
        fall_stack = state + [f'__s{len(state) + 1}']
        return _Plan(instruction, body, state, 'iterator',
                     branch_test='__yielded[1] == nil', taken_stack=state,
                     fall_stack=fall_stack)
    elif op == 'CALL':
        arguments = pop()
        method = instruction.opcode in call_modes['method']
        self_value = pop() if method else None
        function = pop()
        if method:
            invocation = f'{function}({self_value}, __unpack({arguments}, 1, {arguments}.n))'
        else:
            invocation = f'{function}(__unpack({arguments}, 1, {arguments}.n))'
        push(f'__pack({invocation})' if instruction.opcode in call_modes['multret'] else invocation)
    elif op in {'NEGATE', 'NOT', 'LENGTH'}:
        value = pop()
        expression = {'NEGATE': f'-({value})', 'NOT': f'not ({value})',
                      'LENGTH': f'#{value}'}[op]
        push(expression)
    elif op in _BINARY or op.endswith('_CONST') and op[:-6] in _BINARY:
        base = op[:-6] if op.endswith('_CONST') else op
        operator = _BINARY[base]
        if op.endswith('_CONST'):
            literal, value = constant(), pop()
            if instruction.operand_mode == 'stack-constant-left':
                left, right = literal, value
            else:
                left, right = value, literal
        else:
            right, left = pop(), pop()
        expression = (f'math.floor(({left}) / ({right}))' if operator == '//'
                      else f'(({left}) {operator} ({right}))')
        push(expression)
    elif op == 'CONDITIONAL_JUMP':
        condition = pop()
        branch = instruction.branch_when
        test = {'true': condition, 'false': f'not ({condition})',
                'nil': f'({condition}) == nil', 'not-nil': f'({condition}) ~= nil'}.get(branch)
        if test is None:
            raise RecoveryError(f'{proto.identifier} PC {pc}: unknown branch polarity {branch!r}')
        return _Plan(instruction, body, state, 'conditional', branch_test=test,
                     taken_stack=state, fall_stack=state)
    elif op == 'JUMP':
        return _Plan(instruction, body, state, 'jump')
    elif op == 'RETURN_RANGE':
        values = [pop() for _ in range(operand)][::-1]
        body.append(f'return __adjust_pack(__pack({", ".join(values)}), {operand})')
        return _Plan(instruction, body, state, 'return')
    elif op == 'RETURN_EMPTY':
        body.append('return __pack()')
        return _Plan(instruction, body, state, 'return')
    else:
        raise RecoveryError(f'{proto.identifier} PC {pc}: unsupported operation {op!r}')

    expected = height - instruction.stack_pop + instruction.stack_push
    if len(state) != expected:
        raise RecoveryError(f'{proto.identifier} PC {pc}: stack effect disagrees with analysis')
    return _Plan(instruction, body, state)


def _edges(plan, count):
    instruction = plan.instruction
    if plan.kind == 'return':
        return []
    if plan.kind == 'jump':
        return [instruction.operand]
    if plan.kind == 'conditional':
        return [instruction.operand, instruction.next_pc]
    if plan.kind == 'iterator':
        return [instruction.operand, instruction.next_pc]
    return [instruction.next_pc]


def _acyclic(nodes, plans, count):
    indegree = {node: 0 for node in nodes}
    for node in nodes:
        for target in _edges(plans[node], count):
            if target in indegree:
                indegree[target] += 1
    ready = [node for node, degree in indegree.items() if degree == 0]
    visited = 0
    while ready:
        node = ready.pop()
        visited += 1
        for target in _edges(plans[node], count):
            if target in indegree:
                indegree[target] -= 1
                if indegree[target] == 0:
                    ready.append(target)
    return visited == len(nodes)


def _ipostdominators(nodes, plans, count):
    exit_node = count
    graph = {node: [target for target in _edges(plans[node], count)
                    if target in nodes or target == exit_node]
             for node in nodes}
    graph[exit_node] = []
    all_nodes = set(nodes) | {exit_node}
    postdom = {node: ({node} if node == exit_node else set(all_nodes)) for node in all_nodes}
    changed = True
    while changed:
        changed = False
        for node in nodes:
            successors = graph[node] or [exit_node]
            common = set.intersection(*(postdom[target] for target in successors))
            updated = {node} | common
            if updated != postdom[node]:
                postdom[node] = updated
                changed = True
    result = {}
    for node in nodes:
        candidates = postdom[node] - {node}
        result[node] = max(candidates, key=lambda candidate: len(postdom[candidate])) if candidates else exit_node
    return result


def _emit_function_start(proto, name, max_stack):
    lines = [f'-- prototype {proto.identifier}: stack slots lowered to Lua locals',
             f'{name} = function(__parent_scope, __args)',
             '    local __scope = __new_scope(__parent_scope)',
             '    local ' + ', '.join(f'__s{index}' for index in range(1, max_stack + 1))]
    for index, parameter in enumerate(proto.parameters, 1):
        lines.append(f'    __scope.values[{_scope_key(parameter)}] = {{__args[{index}]}}')
    return lines


def _emit_end(proto):
    return ['end']


def _emit_pc_flow(proto, name, plans):
    count = len(proto.instructions)
    safe = proto.identifier.replace('.', '_')
    max_stack = max((len(plan.stack) for plan in plans.values()), default=0)
    max_stack = max(max_stack, max((len(plan.fall_stack or []) for plan in plans.values()), default=0))
    lines = _emit_function_start(proto, name, max_stack)
    lines.append(f'    goto {_label(safe, proto.entry, count)}')
    for pc in sorted(plans):
        plan = plans[pc]
        instruction = plan.instruction
        body = list(plan.body)
        if plan.kind == 'conditional':
            body.extend([f'if {plan.branch_test} then',
                         f'    goto {_label(safe, instruction.operand, count)}', 'end',
                         f'goto {_label(safe, instruction.next_pc, count)}'])
        elif plan.kind == 'iterator':
            body.extend([f'if {plan.branch_test} then',
                         f'    goto {_label(safe, instruction.operand, count)}', 'else',
                         '    __iterator_state.control = __yielded[1]',
                         f'    {plan.fall_stack[-1]} = __yielded',
                         f'    goto {_label(safe, instruction.next_pc, count)}', 'end'])
        elif plan.kind == 'jump':
            target = instruction.operand
            body.append(f'goto {_label(safe, target, count)}')
        elif plan.kind == 'return':
            pass
        else:
            target = instruction.next_pc
            body.append(f'goto {_label(safe, target, count)}' if target != count else 'return __pack()')
        lines.extend([f'    ::{_label(safe, pc, count)}::', '    do'])
        lines.extend('        ' + line for line in body)
        lines.append('    end')
    lines.extend([f'    ::{_label(safe, count, count)}::', '    return __pack()', 'end'])
    return '\n'.join(lines)


def _emit_structured(proto, name, plans, join_of):
    count = len(proto.instructions)
    max_stack = max((len(plan.stack) for plan in plans.values()), default=0)
    max_stack = max(max_stack, max((len(plan.fall_stack or []) for plan in plans.values()), default=0))
    lines = _emit_function_start(proto, name, max_stack)

    def edge(target, stack, stop, indent, active):
        output = []
        if target == count:
            output.append(f'{" " * indent}return __pack()')
        elif target != stop:
            output.extend(path(target, stop, indent, active))
        return output

    def path(start, stop, indent, active):
        output = []
        current = start
        local_active = set(active)
        while current != stop and current != count:
            if current in local_active:
                raise RecoveryError(f'{proto.identifier}: cyclic block encountered during structured lowering')
            local_active.add(current)
            plan = plans[current]
            instruction = plan.instruction
            output.append(f'{" " * indent}do')
            output.extend(f'{" " * (indent + 4)}{line}' for line in plan.body)

            if plan.kind == 'return':
                output.append(f'{" " * indent}end')
                return output
            if plan.kind == 'conditional':
                join = join_of[current]
                output.append(f'{" " * (indent + 4)}if {plan.branch_test} then')
                output.extend(edge(instruction.operand, plan.taken_stack, join,
                                   indent + 8, local_active))
                output.append(f'{" " * (indent + 4)}else')
                output.extend(edge(instruction.next_pc, plan.fall_stack, join,
                                   indent + 8, local_active))
                output.append(f'{" " * (indent + 4)}end')
                output.append(f'{" " * indent}end')
                current = join
                if current == stop:
                    return output
                continue
            if plan.kind == 'iterator':
                join = join_of[current]
                output.append(f'{" " * (indent + 4)}if {plan.branch_test} then')
                output.extend(edge(instruction.operand, plan.taken_stack, join,
                                   indent + 8, local_active))
                output.append(f'{" " * (indent + 4)}else')
                output.append(f'{" " * (indent + 8)}__iterator_state.control = __yielded[1]')
                output.append(f'{" " * (indent + 8)}{plan.fall_stack[-1]} = __yielded')
                output.extend(edge(instruction.next_pc, plan.fall_stack, join,
                                   indent + 8, local_active))
                output.append(f'{" " * (indent + 4)}end')
                output.append(f'{" " * indent}end')
                current = join
                if current == stop:
                    return output
                continue
            target = instruction.operand if plan.kind == 'jump' else instruction.next_pc
            if target == count:
                output.append(f'{" " * indent}return __pack()')
                output.append(f'{" " * indent}end')
                return output
            output.append(f'{" " * indent}end')
            if target == stop:
                return output
            current = target

        return output

    try:
        lines.extend(path(proto.entry, count, 4, set()))
    except (KeyError, RecoveryError, RecursionError):
        return None
    lines.extend(['    return __pack()', 'end'])
    return '\n'.join(lines)


def emit_valueflow(proto, names, call_modes, stack_report):
    """Emit structured Lua for acyclic CFGs, otherwise stackless PC lowering."""
    if not stack_report['complete']:
        return None
    heights = {int(pc): height for pc, height in stack_report['incoming_heights'].items()}
    if proto.entry not in heights:
        return None
    plans = {}
    by_pc = {item.pc: item for item in proto.instructions}
    try:
        for pc, height in heights.items():
            instruction = by_pc[pc]
            plans[pc] = _make_plan(proto, instruction, height, call_modes, names)
    except (RecoveryError, IndexError, TypeError, ValueError):
        return None

    name = names[proto.identifier]
    count = len(proto.instructions)
    nodes = set(plans)
    if _acyclic(nodes, plans, count):
        structured = _emit_structured(proto, name, plans, _ipostdominators(nodes, plans, count))
        if structured is not None:
            return structured
    return _emit_pc_flow(proto, name, plans)
