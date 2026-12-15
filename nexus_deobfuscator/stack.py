"""Stack analysis: stage 4 of the deobfuscation pipeline.

Conservative stack-height dataflow over the handler-derived instruction edges.
It computes the incoming stack height at every PC and reports underflows,
dynamic effects and merge conflicts. Later stages rely on heights agreeing at
every join, so an inconsistent prototype is rejected instead of guessed at.

Input:  a ``Prototype`` with bound handler semantics.
Output: a report with per-PC incoming heights and any problems found.
"""

from collections import deque


_UNREACHED = object()


def _successors(instruction, count, incoming, outgoing):
    if instruction.control_flow in {'return', 'guard-return'}:
        return []
    if instruction.control_flow == 'jump' or instruction.operation == 'JUMP':
        return [(instruction.operand, outgoing)]
    if instruction.control_flow == 'iterator-branch':
        # ITERATOR_NEXT peeks the iterator state; exhaustion leaves the stack
        # untouched, while a yielded tuple is pushed on the fallthrough edge.
        return [(instruction.operand, incoming), (instruction.next_pc, outgoing)]
    if instruction.control_flow == 'conditional-branch':
        return [(instruction.operand, outgoing), (instruction.next_pc, outgoing)]
    return [(instruction.next_pc, outgoing)]


def analyze_stack(prototype):
    """Propagate exact heights until dynamic effects or inconsistent joins appear."""
    instructions = prototype.instructions
    count = len(instructions)
    by_pc = {instruction.pc: instruction for instruction in instructions}
    incoming = {pc: _UNREACHED for pc in by_pc}
    issues = []
    issue_keys = set()

    def issue(kind, **detail):
        key = (kind, tuple(sorted(detail.items())))
        if key not in issue_keys:
            issue_keys.add(key)
            issues.append({'kind': kind, **detail})

    if prototype.entry not in by_pc:
        if count:
            issue('invalid-entry', pc=prototype.entry, instruction_count=count)
        return {'complete': False, 'reachable_instructions': 0,
                'known_instructions': 0, 'unknown_instructions': 0,
                'incoming_heights': {}, 'issues': issues}

    incoming[prototype.entry] = 0
    pending = deque([prototype.entry])
    while pending:
        pc = pending.popleft()
        instruction = by_pc[pc]
        height = incoming[pc]
        if height is _UNREACHED:
            continue
        if instruction.stack_pop is None or instruction.stack_push is None or height is None:
            outgoing = None
        elif height < instruction.stack_pop:
            issue('stack-underflow', pc=pc, height=height, required=instruction.stack_pop,
                  operation=instruction.operation)
            outgoing = None
        else:
            outgoing = height - instruction.stack_pop + instruction.stack_push

        for target, edge_height in _successors(instruction, count, height, outgoing):
            if target == count:
                continue
            if target not in by_pc:
                issue('invalid-control-target', pc=pc, target=target,
                      operation=instruction.operation)
                continue
            previous = incoming[target]
            if previous is _UNREACHED:
                merged = edge_height
            elif previous is None or edge_height is None:
                merged = None
            elif previous == edge_height:
                merged = previous
            else:
                issue('stack-height-merge', pc=target, left=previous, right=edge_height)
                merged = None
            if merged is not previous:
                incoming[target] = merged
                pending.append(target)

    reachable = {pc: height for pc, height in incoming.items() if height is not _UNREACHED}
    known = sum(height is not None for height in reachable.values())
    unknown = len(reachable) - known
    return {
        'complete': not issues and unknown == 0,
        'reachable_instructions': len(reachable),
        'known_instructions': known,
        'unknown_instructions': unknown,
        'incoming_heights': {str(pc): height for pc, height in sorted(reachable.items())},
        'issues': issues,
    }
