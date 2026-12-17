import json
from pathlib import Path

import pytest

from nexus_deobfuscator.cli import main
from nexus_deobfuscator.container import Reader, parse_container
from nexus_deobfuscator.decoder import decode
from nexus_deobfuscator.errors import RecoveryError
from nexus_deobfuscator.wrapper import extract
from nexus_deobfuscator.handlers import _derive_helpers, analyze_handler, bind_handlers
from nexus_deobfuscator.model import Instruction, Prototype
from nexus_deobfuscator.stack import analyze_stack
from nexus_deobfuscator.ir import prototype_ir
from nexus_deobfuscator.syntax import parse
from nexus_deobfuscator.translator import render_lua


ROOT = Path(__file__).resolve().parents[1] / 'samples'
FIXTURES = {
    'sample.lua': (19, 1793),
    'sample 2.lua': (18, 1835),
    'sample 3.lua': (34, 6792),
}


@pytest.mark.parametrize('filename,expected', FIXTURES.items())
@pytest.mark.parametrize('variant', range(3))
def test_supplied_fixtures_fully_validate(filename, expected, variant):
    wrapper = extract((ROOT / filename).read_text(encoding='utf-8'))
    decoded = decode(wrapper, variant)
    root = parse_container(decoded.data, wrapper)
    assert bind_handlers(root, wrapper) == []
    prototypes = list(root.walk())

    assert (len(prototypes), sum(len(p.instructions) for p in prototypes)) == expected
    assert all(report['valid'] for proto in prototypes
               for report in proto.section_checksums.values())
    assert not any(proto.child_errors for proto in prototypes)
    assert len(decoded.stages) == 10
    if filename == 'sample 3.lua':
        assert decoded.numeric_mode == 'signed32-generator'
        assert decoded.diagnostics
    else:
        assert decoded.numeric_mode == 'lua'
        assert not decoded.diagnostics


def test_malformed_varints_are_rejected():
    with pytest.raises(RecoveryError, match='overlong varint'):
        Reader(b'\x80\x80\x80\x80\x80').varint()
    with pytest.raises(RecoveryError, match='truncated read'):
        Reader(b'').varint()


def test_stack_analysis_marks_underflows_dynamic_effects_and_merge_conflicts():
    prototype = Prototype(
        identifier='synthetic', seed=0, flags=0, opcode_bias=0,
        opcode_inverse=1, opcode_salt=0, parameters=[], constants=[], entry=0,
        instructions=[
            Instruction(0, 1, 0, 0, (1, 0, 0), 0, 'PUSH_NIL',
                        stack_pop=0, stack_push=1),
            Instruction(1, 3, 0, 2, (3, 0, 2), 0, 'CONDITIONAL_JUMP',
                        stack_pop=1, stack_push=0, control_flow='conditional-branch',
                        branch_when='true'),
            Instruction(2, 3, 0, 0, (3, 0, 0), 0, 'PUSH_NIL',
                        stack_pop=0, stack_push=1),
            Instruction(3, 4, 0, 0, (4, 0, 0), 0, 'RETURN_RANGE',
                        stack_pop=None, stack_push=0, control_flow='return'),
        ],
    )
    report = analyze_stack(prototype)
    assert any(issue['kind'] == 'stack-height-merge' for issue in report['issues'])
    assert report['incoming_heights']['3'] is None
    assert report['unknown_instructions'] >= 1

    underflow = Prototype(
        identifier='underflow', seed=0, flags=0, opcode_bias=0,
        opcode_inverse=1, opcode_salt=0, parameters=[], constants=[], entry=0,
        instructions=[Instruction(0, 1, 0, 0, (1, 0, 0), 0, 'POP',
                                  stack_pop=1, stack_push=0)],
    )
    assert analyze_stack(underflow)['issues'][0]['kind'] == 'stack-underflow'


def test_static_lua_translation_executes_synthetic_multi_return_program():
    lupa = pytest.importorskip('lupa')
    wrapper = extract((ROOT / 'sample.lua').read_text(encoding='utf-8'))
    checksums = {section: {'expected': 1, 'actual': 1, 'valid': True, 'length': 0}
                 for section in range(5)}

    def instruction(pc, next_pc, opcode, operand, operation, **semantics):
        return Instruction(pc, next_pc, opcode, operand, (next_pc, opcode, operand), 0,
                           operation, **semantics)

    root = Prototype(
        identifier='synthetic', seed=0, flags=0, opcode_bias=0, opcode_inverse=1,
        opcode_salt=0, parameters=[], constants=[b'sum_pair', 20, 22], entry=0,
        instructions=[
            instruction(0, 1, 1, 0, 'LOAD_NAME', stack_pop=0, stack_push=1,
                        operand_mode='name'),
            instruction(1, 2, 55, 1, 'LOAD_CONSTANT', stack_pop=0, stack_push=1),
            instruction(2, 3, 55, 2, 'LOAD_CONSTANT', stack_pop=0, stack_push=1),
            instruction(3, 4, 14, 2, 'PACK_STACK_RANGE', stack_pop=None, stack_push=1),
            instruction(4, 5, 3, 0, 'CALL', stack_pop=None, stack_push=None),
            instruction(5, 6, 8, 1, 'RETURN_RANGE', stack_pop=None, stack_push=0,
                        control_flow='return'),
        ],
        section_checksums=checksums,
    )
    lua = lupa.LuaRuntime(unpack_returned_tuples=True)
    lua.globals().sum_pair = lua.eval('function(a, b) return a + b, a - b end')

    result = lua.execute(render_lua(root, wrapper))

    assert result['n'] == 2
    assert result[1] == 42
    assert result[2] == -2


def test_static_lua_translation_preserves_closure_arguments_and_nil_returns():
    lupa = pytest.importorskip('lupa')
    wrapper = extract((ROOT / 'sample.lua').read_text(encoding='utf-8'))
    checksums = {section: {'expected': 1, 'actual': 1, 'valid': True, 'length': 0}
                 for section in range(5)}

    def instruction(pc, next_pc, opcode, operand, operation, **semantics):
        return Instruction(pc, next_pc, opcode, operand, (next_pc, opcode, operand), 0,
                           operation, **semantics)

    child = Prototype(
        identifier='child', seed=0, flags=0, opcode_bias=0, opcode_inverse=1,
        opcode_salt=0, parameters=[b'123'], constants=[123], entry=0,
        instructions=[
            instruction(0, 1, 1, 0, 'LOAD_NAME', stack_pop=0, stack_push=1,
                        operand_mode='name'),
            instruction(1, 2, 65, 0, 'PUSH_NIL', stack_pop=0, stack_push=1),
            instruction(2, 3, 8, 2, 'RETURN_RANGE', stack_pop=None, stack_push=0,
                        control_flow='return'),
        ],
        section_checksums=checksums,
    )
    root = Prototype(
        identifier='root', seed=0, flags=0, opcode_bias=0, opcode_inverse=1,
        opcode_salt=0, parameters=[], constants=[42], entry=0,
        instructions=[
            instruction(0, 1, 69, 0, 'CLOSURE', stack_pop=0, stack_push=1),
            instruction(1, 2, 55, 0, 'LOAD_CONSTANT', stack_pop=0, stack_push=1),
            instruction(2, 3, 14, 1, 'PACK_STACK_RANGE', stack_pop=None, stack_push=1),
            instruction(3, 4, 3, 0, 'CALL', stack_pop=None, stack_push=None),
            instruction(4, 5, 8, 1, 'RETURN_RANGE', stack_pop=None, stack_push=0,
                        control_flow='return'),
        ],
        children=[child], section_checksums=checksums,
    )
    lua = lupa.LuaRuntime(unpack_returned_tuples=True)

    result = lua.execute(render_lua(root, wrapper))

    # A VM closure is an ordinary Lua function: it returns its values, not the internal
    # pack, so the multi-return call forwards both 42 and the trailing nil.
    assert result['n'] == 2
    assert result[1] == 42
    assert result[2] is None


def test_static_lua_translation_preserves_conditional_pc_edges():
    lupa = pytest.importorskip('lupa')
    wrapper = extract((ROOT / 'sample.lua').read_text(encoding='utf-8'))
    checksums = {section: {'expected': 1, 'actual': 1, 'valid': True, 'length': 0}
                 for section in range(5)}

    def instruction(pc, next_pc, opcode, operand, operation, **semantics):
        return Instruction(pc, next_pc, opcode, operand, (next_pc, opcode, operand), 0,
                           operation, **semantics)

    root = Prototype(
        identifier='branch', seed=0, flags=0, opcode_bias=0, opcode_inverse=1,
        opcode_salt=0, parameters=[b'1'], constants=[1, 10, 20], entry=0,
        instructions=[
            instruction(0, 1, 1, 0, 'LOAD_NAME', stack_pop=0, stack_push=1,
                        operand_mode='name'),
            instruction(1, 2, 12, 4, 'CONDITIONAL_JUMP', stack_pop=1, stack_push=0,
                        control_flow='conditional-branch', branch_when='true'),
            instruction(2, 3, 55, 1, 'LOAD_CONSTANT', stack_pop=0, stack_push=1),
            instruction(3, 5, 6, 5, 'JUMP', stack_pop=0, stack_push=0,
                        control_flow='jump'),
            instruction(4, 5, 55, 2, 'LOAD_CONSTANT', stack_pop=0, stack_push=1),
            instruction(5, 6, 8, 1, 'RETURN_RANGE', stack_pop=None, stack_push=0,
                        control_flow='return'),
        ],
        section_checksums=checksums,
    )
    lua = lupa.LuaRuntime(unpack_returned_tuples=True)

    when_false = lua.execute(render_lua(root, wrapper), False)
    when_true = lua.execute(render_lua(root, wrapper), True)

    assert when_false['n'] == 1 and when_false[1] == 10
    assert when_true['n'] == 1 and when_true[1] == 20


def test_decode_cli_writes_bytes_and_reports_validation(tmp_path, capsys):
    output = tmp_path / 'sample.bin'
    result = main(['decode', str(ROOT / 'sample 3.lua'), '--variant', '2', '-o', str(output)])

    assert result == 0
    wrapper = extract((ROOT / 'sample 3.lua').read_text(encoding='utf-8'))
    assert output.read_bytes() == decode(wrapper, 2).data
    report = capsys.readouterr().err
    assert 'container=valid prototypes=34' in report
    assert 'numeric_mode=signed32-generator' in report


def test_inspect_and_decompile_cli_make_distinct_artifacts(tmp_path):
    inspect_path = tmp_path / 'inspection.json'
    source_path = tmp_path / 'translated.lua'
    listing_path = tmp_path / 'fallback.txt'
    source = str(ROOT / 'sample.lua')

    assert main(['inspect', source, '-o', str(inspect_path)]) == 0
    assert main(['decompile', source, '-o', str(source_path)]) == 0
    assert main(['decompile', source, '--fallback', '-o', str(listing_path)]) == 0

    inspection = json.loads(inspect_path.read_text(encoding='utf-8'))
    translated = source_path.read_text(encoding='utf-8')
    listing = listing_path.read_text(encoding='utf-8')
    assert inspection['format'] == 'nexus-wrapper-inspection-v1'
    assert 'Handler labels are structural classifications' in inspection['notes'][1]
    assert translated.startswith('-- Decompiled with NexusServices Deobfuscator')
    parse(translated)
    literal_path = tmp_path / 'literal.lua'
    assert main(['decompile', source, '--low-level', '-o', str(literal_path)]) == 0
    literal = literal_path.read_text(encoding='utf-8')
    assert literal.startswith('-- Generated Lua source;')
    parse(literal)
    assert listing.startswith('; LOW-LEVEL FALLBACK:')
    assert 'stack=' in listing and 'flow=' in listing


def test_json_disassembly_and_ir_are_valid_json(tmp_path):
    source = str(ROOT / 'sample 3.lua')
    disassembly_path = tmp_path / 'disassembly.json'
    ir_path = tmp_path / 'ir.json'

    assert main(['disassemble', source, '--json', '-o', str(disassembly_path)]) == 0
    assert main(['ir', source, '-o', str(ir_path)]) == 0

    disassembly = json.loads(disassembly_path.read_text(encoding='utf-8'))
    ir = json.loads(ir_path.read_text(encoding='utf-8'))
    assert len(disassembly['prototypes']) == 34
    assert ir['format'] == 'nexus-ir-v1'
    assert len(ir['prototypes']) == 34
    decoded_rows = [row for proto in disassembly['prototypes'] for row in proto['instructions']]
    ir_rows = [row for proto in ir['prototypes'] for block in proto['blocks']
               for row in block['instructions']]
    conditional_edges = [edge for proto in ir['prototypes'] for block in proto['blocks']
                         for edge in block['edges']
                         if edge['condition'] in {'true', 'false', 'nil', 'not-nil'}]
    assert any(row['control_flow'] == 'conditional-branch' for row in decoded_rows)
    assert {'true', 'false'} <= {row['branch_when'] for row in decoded_rows
                                  if row['control_flow'] == 'conditional-branch'}
    assert all('stack_pop' in row and 'operand_mode' in row for row in ir_rows)
    assert any(edge['condition'] == 'true' for edge in conditional_edges)
    assert any(edge['condition'] == 'false' for edge in conditional_edges)


@pytest.mark.parametrize('filename', FIXTURES)
def test_extracted_handlers_have_explicit_semantic_classifications(filename):
    wrapper = extract((ROOT / filename).read_text(encoding='utf-8'))
    helpers = _derive_helpers(wrapper)
    semantics = [analyze_handler(handler, helpers) for handler in wrapper.handlers.values()]

    assert semantics
    assert all(item.operation not in {'', 'UNCLASSIFIED', 'TABLE_OR_SCOPE'} for item in semantics)
    assert any(item.operation == 'CONDITIONAL_JUMP' and item.branch_when in {'true', 'false'}
               for item in semantics)
    assert any(item.operation.endswith('_CONST') and item.operand_mode.startswith('stack-constant')
               for item in semantics)


@pytest.mark.parametrize('filename', FIXTURES)
def test_each_fixture_emits_parseable_lua_source(filename):
    wrapper = extract((ROOT / filename).read_text(encoding='utf-8'))
    decoded = decode(wrapper, 0)
    root = parse_container(decoded.data, wrapper)
    generated = render_lua(root, wrapper)
    reports = [analyze_stack(prototype) for prototype in root.walk()]

    assert generated.startswith('-- Generated Lua source;')
    parse(generated)
    assert all(report['complete'] for report in reports)
    assert 'local __run' not in generated
    assert 'code={' not in generated
    assert (generated.count('lifted to straight-line Lua expressions')
            + generated.count('stack slots lowered to Lua locals')) == FIXTURES[filename][0]
    lupa = pytest.importorskip('lupa')
    compiled, error = lupa.LuaRuntime().eval(
        'function(source) local chunk, message = load(source); return chunk ~= nil, message end'
    )(generated)
    assert compiled, error
    if filename == 'sample.lua':
        assert 'local function __lifted_0_5' in generated
        assert '..' in generated
        root_source = generated.split('-- prototype 0.0:', 1)[0]
        assert '::__pc_0_' not in root_source
        assert 'if ' in root_source and 'then' in root_source


def test_cfg_follows_encoded_pc_edges_instead_of_array_order():
    wrapper = extract((ROOT / 'sample.lua').read_text(encoding='utf-8'))
    root = parse_container(decode(wrapper, 0).data, wrapper)
    bind_handlers(root, wrapper)
    prototype = next(item for item in root.walk() if item.identifier == '0.5')

    cfg = prototype_ir(prototype)

    assert len(cfg['blocks']) == 1
    assert [row['pc'] for row in cfg['blocks'][0]['instructions']] == [2, 0, 1, 3]


def _encode_varint(value):
    output = bytearray()
    while value >= 128:
        output.append((value & 127) | 128)
        value >>= 7
    output.append(value)
    return bytes(output)


def test_salvage_records_checksum_failure_without_disabling_guard_checks():
    wrapper = extract((ROOT / 'sample.lua').read_text(encoding='utf-8'))
    blob = bytearray(decode(wrapper, 0).data)
    cursor = Reader(blob)
    cursor.read(4)
    cursor.varint()  # format version
    cursor.varint()  # root seed
    cursor.varint()  # section count
    cursor.varint()  # first section tag
    cursor.string()  # encrypted section
    checksum_start = cursor.pos
    original = cursor.varint()
    checksum_end = cursor.pos
    replacement = _encode_varint(original ^ 1)
    assert len(replacement) == checksum_end - checksum_start
    blob[checksum_start:checksum_end] = replacement

    with pytest.raises(RecoveryError, match='section .* checksum mismatch'):
        parse_container(bytes(blob), wrapper)
    recovered = parse_container(bytes(blob), wrapper, strict_checksums=False)
    assert sum(not row['valid'] for row in recovered.section_checksums.values()) == 1
    assert len(list(recovered.walk())) == 19
