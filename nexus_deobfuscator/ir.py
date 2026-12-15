"""IR export: instruction-level control-flow graph as JSON.

Builds a conservative intermediate representation of every prototype: basic
blocks, the instructions in each, and edges labelled with their branch
condition (true / false / nil / not-nil / fallthrough). It backs the ``ir``
command and is meant for inspecting the recovered control flow by hand or with
other tools.

Input:  the prototype tree with bound semantics.
Output: a ``nexus-ir-v1`` JSON document.
"""

from dataclasses import asdict, dataclass
from .model import Prototype
from .stack import analyze_stack


@dataclass
class BasicBlock:
    start: int
    end: int
    instructions: list[dict]
    successors: list[int]
    edges: list[dict]


def _edge(target, condition, instruction_count):
    if target == instruction_count:
        return {'target': None, 'condition': condition, 'exit': True, 'valid': True}
    return {'target': target, 'condition': condition, 'exit': False,
            'valid': 0 <= target < instruction_count}


def _complement(condition):
    return {'true': 'false', 'false': 'true', 'nil': 'not-nil', 'not-nil': 'nil'}.get(condition)


def _instruction_edges(instruction, instruction_count):
    if instruction.control_flow in {'return', 'guard-return'} or instruction.operation.startswith('RETURN'):
        return []
    if instruction.control_flow == 'jump' or instruction.operation == 'JUMP':
        return [_edge(instruction.operand, 'always', instruction_count)]
    if instruction.control_flow in {'conditional-branch', 'iterator-branch'}:
        taken_when = instruction.branch_when or 'taken'
        return [
            _edge(instruction.operand, taken_when, instruction_count),
            _edge(instruction.next_pc, _complement(instruction.branch_when) or 'not-taken',
                  instruction_count),
        ]
    return [_edge(instruction.next_pc, 'always', instruction_count)]


def prototype_ir(prototype: Prototype):
    """Build CFG blocks by following encoded PC edges, never physical adjacency."""
    checksum_report = {str(section): dict(report)
                      for section, report in prototype.section_checksums.items()}
    if not prototype.instructions:
        return {'id': prototype.identifier, 'entry': prototype.entry,
                'section_checksums': checksum_report, 'child_errors': prototype.child_errors,
                'stack_analysis': analyze_stack(prototype), 'blocks': []}
    by_pc = {instruction.pc: instruction for instruction in prototype.instructions}
    count = len(prototype.instructions)
    edges_by_pc = {pc: _instruction_edges(instruction, count)
                   for pc, instruction in by_pc.items()}
    predecessors = {pc: set() for pc in by_pc}
    for pc, edges in edges_by_pc.items():
        for edge in edges:
            target = edge['target']
            if edge['valid'] and not edge['exit']:
                predecessors[target].add(pc)

    leaders = {prototype.entry} if prototype.entry in by_pc else set()
    for pc, instruction in by_pc.items():
        edges = edges_by_pc[pc]
        if len(predecessors[pc]) != 1:
            leaders.add(pc)
        if instruction.control_flow in {'jump', 'conditional-branch', 'iterator-branch'}:
            leaders.update(edge['target'] for edge in edges
                           if edge['valid'] and not edge['exit'])
        if len(edges) > 1:
            leaders.update(edge['target'] for edge in edges
                           if edge['valid'] and not edge['exit'])

    def collect_block(start, visited):
        rows = []
        pc = start
        while pc in by_pc and pc not in visited:
            visited.add(pc)
            instruction = by_pc[pc]
            rows.append(instruction)
            outgoing = edges_by_pc[pc]
            if (len(outgoing) != 1 or instruction.control_flow != 'fallthrough'
                    or instruction.operation.startswith('RETURN')):
                break
            edge = outgoing[0]
            target = edge['target']
            if not edge['valid'] or edge['exit'] or target in leaders or target in visited:
                break
            pc = target
        return rows

    blocks_by_start = {}
    visited = set()
    ordered_leaders = sorted(pc for pc in leaders if pc in by_pc)
    for leader in ordered_leaders:
        if leader not in visited:
            blocks_by_start[leader] = collect_block(leader, visited)
    while len(visited) < len(by_pc):
        orphan = min(set(by_pc) - visited)
        leaders.add(orphan)
        blocks_by_start[orphan] = collect_block(orphan, visited)

    pc_to_block = {pc: start for start, rows in blocks_by_start.items() for pc in (row.pc for row in rows)}
    blocks = []
    for start, rows in sorted(blocks_by_start.items()):
        last = rows[-1]
        edges = []
        for edge in edges_by_pc[last.pc]:
            copied = dict(edge)
            target = copied['target']
            if copied['valid'] and not copied['exit']:
                copied['target'] = pc_to_block[target]
            edges.append(copied)
        successors = sorted({edge['target'] for edge in edges
                             if edge['valid'] and not edge['exit']})
        blocks.append(BasicBlock(start, last.pc, [asdict(row) for row in rows],
                                  successors, edges))
    return {'id': prototype.identifier, 'entry': prototype.entry,
            'section_checksums': checksum_report,
            'child_errors': prototype.child_errors,
            'stack_analysis': analyze_stack(prototype),
            'blocks': [asdict(block) for block in blocks]}


def program_ir(root: Prototype):
    return {'format': 'nexus-ir-v1', 'prototypes': [prototype_ir(p) for p in root.walk()]}
