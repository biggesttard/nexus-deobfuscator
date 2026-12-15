"""Disassembler: human- and machine-readable bytecode listings.

Renders recovered instructions with their wrapper-derived handler names,
operands, stack effects and control flow, as plain text or JSON. It also
produces the ``--fallback`` listing, an annotated dump that makes no claim of
being source code.

Input:  the prototype tree and ``Wrapper``.
Output: text or JSON listings.
"""

import json
from .handlers import bind_handlers, handler_text


def _json_value(value):
    if isinstance(value, bytes):
        try:
            return value.decode('utf-8')
        except UnicodeDecodeError:
            return {'encoding': 'hex', 'value': value.hex()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    return value


def disassemble(root, wrapper, *, include_handlers=False):
    missing = bind_handlers(root, wrapper)
    lines = [f'; NexusServices VM — source sha256 {wrapper.source_hash}',
             '; operation names are derived from handler shape; UNCLASSIFIED retains raw fields',
             f'; signature={wrapper.signature!r} payload variants=3 handler selectors={len(wrapper.handlers)}']
    if missing:
        lines.append(f'; unsupported dispatch selectors: {missing}')
    for prototype in root.walk():
        lines.append('')
        lines.append(f'.prototype {prototype.identifier} seed=0x{prototype.seed:08x} '
                     f'flags={prototype.flags} entry={prototype.entry} instructions={len(prototype.instructions)}')
        for section, report in sorted(prototype.section_checksums.items()):
            state = 'ok' if report['valid'] else 'MISMATCH'
            lines.append(f'; section {section} checksum={state} expected={report["expected"]} '
                         f'actual={report["actual"]} bytes={report["length"]}')
        for child_error in prototype.child_errors:
            lines.append(f'; unparsed child {prototype.identifier}.{child_error["index"]} '
                         f'bytes={child_error["bytes"]} sha256={child_error["sha256"]}: '
                         f'{child_error["error"]}')
        lines.append(f'; params={prototype.parameters!r}')
        lines.append(f'; constants={prototype.constants!r}')
        for row in prototype.instructions:
            op = row.operation or 'MISSING_HANDLER'
            lines.append(f'{row.pc:06d}: {op:<20} dispatch={row.dispatch_selector:3} '
                         f'next={row.next_pc:6} opcode={row.opcode:3} operand={row.operand:10} '
                         f'raw={row.raw!r} guard={row.guard:3} '
                         f'stack={row.stack_pop}->{row.stack_push} mode={row.operand_mode} '
                         f'flow={row.control_flow}:{row.branch_when}')
            if include_handlers and row.dispatch_selector is not None:
                for handler_line in handler_text(wrapper, row.dispatch_selector).splitlines():
                    lines.append(f'        ; {handler_line}')
    return '\n'.join(lines) + '\n'


def disassemble_json(root, wrapper):
    bind_handlers(root, wrapper)
    result = {
        'format': 'nexus-disassembly-v1',
        'source_sha256': wrapper.source_hash,
        'signature': wrapper.signature.decode('ascii', errors='replace'),
        'prototypes': [],
    }
    for prototype in root.walk():
        result['prototypes'].append({
            'id': prototype.identifier, 'seed': prototype.seed, 'flags': prototype.flags,
            'entry': prototype.entry, 'parameters': _json_value(prototype.parameters),
            'constants': _json_value(prototype.constants),
            'section_checksums': {str(section): report
                                  for section, report in prototype.section_checksums.items()},
            'child_errors': prototype.child_errors,
            'instructions': [
                {'pc': row.pc, 'operation': row.operation, 'dispatch_selector': row.dispatch_selector,
                 'next_pc': row.next_pc, 'opcode': row.opcode, 'operand': row.operand,
                 'raw': list(row.raw), 'guard': row.guard,
                 'operand_mode': row.operand_mode, 'stack_pop': row.stack_pop,
                 'stack_push': row.stack_push, 'control_flow': row.control_flow,
                 'branch_when': row.branch_when}
                for row in prototype.instructions
            ],
        })
    return json.dumps(result, indent=2, ensure_ascii=False) + '\n'


def low_level_fallback(root, wrapper):
    """Explicit, non-structured fallback retaining every decoded instruction field."""
    return ('; LOW-LEVEL FALLBACK: no structured source claim is made.\n'
            '; Every instruction, handler selector, operand, and guard is retained.\n'
            + disassemble(root, wrapper, include_handlers=True))
