"""Structured decompilation: readable output that must behave like the literal translation."""

import re
from pathlib import Path

import pytest

from nexus_deobfuscator.cli import main
from nexus_deobfuscator.container import parse_container
from nexus_deobfuscator.decoder import decode
from nexus_deobfuscator.decompiler import render_structured
from nexus_deobfuscator.wrapper import extract
from nexus_deobfuscator.model import Instruction, Prototype
from nexus_deobfuscator.translator import render_lua
from nexus_deobfuscator.verifier import differential_check


ROOT = Path(__file__).resolve().parents[1] / 'samples'
FIXTURES = ['sample.lua', 'sample 2.lua', 'sample 3.lua']
CHECKSUMS = {section: {'expected': 1, 'actual': 1, 'valid': True, 'length': 0}
             for section in range(5)}


def _recover(filename):
    wrapper = extract((ROOT / filename).read_text(encoding='utf-8'))
    return wrapper, parse_container(decode(wrapper, wrapper.genuine_variant).data, wrapper)


def test_environment_fingerprint_selects_the_genuine_payload_copy():
    # The two other copies decode and validate too, but their strings are sabotaged.
    expected = {'sample.lua': 1, 'sample 2.lua': 2, 'sample 3.lua': 1}
    for filename, variant in expected.items():
        assert extract((ROOT / filename).read_text(encoding='utf-8')).genuine_variant == variant

    wrapper, root = _recover('sample 3.lua')
    source = render_structured(root, wrapper)
    for genuine in ('"StarterGui"', '"RunService"', '"Humanoid"', '"DataModel"'):
        assert genuine in source
    for decoy in ('StarterGvi', 'RunSerwice', 'Hvmanoid', 'Wprkspace', '"Instance "', '"DataMode"'):
        assert decoy not in source


def _instruction(pc, next_pc, opcode, operand, operation, **semantics):
    return Instruction(pc, next_pc, opcode, operand, (next_pc, opcode, operand), 0,
                       operation, **semantics)


def _compiles(lupa, source):
    runtime = lupa.LuaRuntime()
    return runtime.eval(
        'function(source) local chunk, message = load(source); return chunk ~= nil, message end'
    )(source)


@pytest.mark.parametrize('filename', FIXTURES)
def test_structured_output_is_readable_lua(filename):
    wrapper, root = _recover(filename)
    luau = render_structured(root, wrapper, dialect='luau')
    wrapper, root = _recover(filename)
    lua = render_structured(root, wrapper, dialect='lua')

    for source in (luau, lua):
        assert source.startswith('-- Decompiled with NexusServices Deobfuscator')
        # None of the VM machinery survives: no scopes, packs or per-PC labels.
        for artifact in ('__scope', '__pack', '__get_name', '__proto', '::__pc_'):
            assert artifact not in source
    if filename == "sample 3.lua":
        assert "local upButton =" in luau
        assert "local speedLabel =" in luau
        assert "speed > upperLimit" in luau
    assert not re.search(r'\bgoto\b', luau)
    lupa = pytest.importorskip('lupa')
    compiled, error = _compiles(lupa, lua)
    assert compiled, error


@pytest.mark.parametrize('filename', FIXTURES)
def test_structured_output_matches_literal_translation_at_runtime(filename):
    pytest.importorskip('lupa')
    wrapper, root = _recover(filename)
    reference = render_lua(root, wrapper)
    wrapper, root = _recover(filename)
    candidate = render_structured(root, wrapper, dialect='lua')

    reports = differential_check(reference, candidate, seeds=(1,), packed_reference=True)
    assert reports
    for key, report in reports:
        assert report.ok, (key, report.mismatch)
        assert report.compared_events > 0


def test_structured_names_localized_builtins_after_their_globals():
    wrapper, root = _recover('sample.lua')
    source = render_structured(root, wrapper)

    assert 'local type, typeof, pcall, error, rawget' in source
    assert 'local random = math.random' in source
    assert 'local function checkCondition(condition, code)' in source
    assert 'local methodName =' in source
    assert 'local service = game:GetService(serviceName)' in source
    assert 'local expectedType =' in source
    assert 'end\n\nlocal function' in source
    assert 'print(' in source


def _multi_return_program():
    return Prototype(
        identifier='synthetic', seed=0, flags=0, opcode_bias=0, opcode_inverse=1,
        opcode_salt=0, parameters=[], constants=[b'sum_pair', 20, 22], entry=0,
        instructions=[
            _instruction(0, 1, 1, 0, 'LOAD_NAME', stack_pop=0, stack_push=1, operand_mode='name'),
            _instruction(1, 2, 55, 1, 'LOAD_CONSTANT', stack_pop=0, stack_push=1),
            _instruction(2, 3, 55, 2, 'LOAD_CONSTANT', stack_pop=0, stack_push=1),
            _instruction(3, 4, 14, 2, 'PACK_STACK_RANGE', stack_pop=None, stack_push=1),
            _instruction(4, 5, 3, 0, 'CALL', stack_pop=None, stack_push=None),
            _instruction(5, 6, 8, 1, 'RETURN_RANGE', stack_pop=None, stack_push=0,
                         control_flow='return'),
        ],
        section_checksums=CHECKSUMS,
    )


def _closure_program():
    child = Prototype(
        identifier='child', seed=0, flags=0, opcode_bias=0, opcode_inverse=1,
        opcode_salt=0, parameters=[b'123'], constants=[123], entry=0,
        instructions=[
            _instruction(0, 1, 1, 0, 'LOAD_NAME', stack_pop=0, stack_push=1, operand_mode='name'),
            _instruction(1, 2, 65, 0, 'PUSH_NIL', stack_pop=0, stack_push=1),
            _instruction(2, 3, 8, 2, 'RETURN_RANGE', stack_pop=None, stack_push=0,
                         control_flow='return'),
        ],
        section_checksums=CHECKSUMS,
    )
    return Prototype(
        identifier='root', seed=0, flags=0, opcode_bias=0, opcode_inverse=1,
        opcode_salt=0, parameters=[], constants=[42], entry=0,
        instructions=[
            _instruction(0, 1, 69, 0, 'CLOSURE', stack_pop=0, stack_push=1),
            _instruction(1, 2, 55, 0, 'LOAD_CONSTANT', stack_pop=0, stack_push=1),
            _instruction(2, 3, 14, 1, 'PACK_STACK_RANGE', stack_pop=None, stack_push=1),
            _instruction(3, 4, 3, 0, 'CALL', stack_pop=None, stack_push=None),
            _instruction(4, 5, 8, 1, 'RETURN_RANGE', stack_pop=None, stack_push=0,
                         control_flow='return'),
        ],
        children=[child], section_checksums=CHECKSUMS,
    )


def _branch_program():
    return Prototype(
        identifier='branch', seed=0, flags=0, opcode_bias=0, opcode_inverse=1,
        opcode_salt=0, parameters=[b'1'], constants=[1, 10, 20], entry=0,
        instructions=[
            _instruction(0, 1, 1, 0, 'LOAD_NAME', stack_pop=0, stack_push=1, operand_mode='name'),
            _instruction(1, 2, 12, 4, 'CONDITIONAL_JUMP', stack_pop=1, stack_push=0,
                         control_flow='conditional-branch', branch_when='true'),
            _instruction(2, 3, 55, 1, 'LOAD_CONSTANT', stack_pop=0, stack_push=1),
            _instruction(3, 5, 6, 5, 'JUMP', stack_pop=0, stack_push=0, control_flow='jump'),
            _instruction(4, 5, 55, 2, 'LOAD_CONSTANT', stack_pop=0, stack_push=1),
            _instruction(5, 6, 8, 1, 'RETURN_RANGE', stack_pop=None, stack_push=0,
                         control_flow='return'),
        ],
        section_checksums=CHECKSUMS,
    )


def _run(lupa, source, *args, packed=False):
    runtime = lupa.LuaRuntime(unpack_returned_tuples=False)
    runtime.globals().sum_pair = runtime.eval('function(a, b) return a + b, a - b end')
    # The literal translation's chunk returns its internal pack; the structured one returns
    # the values themselves, exactly like the original program.
    pack = runtime.eval('function(chunk, ...) return chunk(...) end' if packed else
                        'function(chunk, ...) return table.pack(chunk(...)) end')
    chunk = runtime.eval('function(source) return assert(load(source)) end')(source)
    result = pack(chunk, *args)
    return [result[index] for index in range(1, result['n'] + 1)]


@pytest.mark.parametrize('emit', [render_lua, render_structured], ids=['literal', 'structured'])
def test_synthetic_programs_agree_across_emitters(emit):
    lupa = pytest.importorskip('lupa')
    wrapper = extract((ROOT / 'sample.lua').read_text(encoding='utf-8'))
    packed = emit is render_lua
    if not packed:
        def emit(root, wrapper):  # noqa: F811 - pin the dialect real Lua can load
            return render_structured(root, wrapper, dialect='lua')

    assert _run(lupa, emit(_multi_return_program(), wrapper), packed=packed) == [42, -2]
    assert _run(lupa, emit(_closure_program(), wrapper), packed=packed) == [42, None]
    branch = emit(_branch_program(), wrapper)
    assert _run(lupa, branch, False, packed=packed) == [10]
    assert _run(lupa, branch, True, packed=packed) == [20]


def test_decompile_and_verify_cli(tmp_path, capsys):
    source = str(ROOT / 'sample.lua')
    luau_path, lua_path, report_path = (tmp_path / 'out.luau', tmp_path / 'out.lua',
                                        tmp_path / 'verify.txt')

    assert main(['decompile', source, '-o', str(luau_path)]) == 0
    assert main(['decompile', source, '--dialect', 'lua', '--strict', '-o', str(lua_path)]) == 0
    for path in (luau_path, lua_path):
        text = path.read_text(encoding='utf-8')
        assert text.count('--') == 1 and not re.search(r'\bgoto\b|\bcontinue\b', text)

    pytest.importorskip('lupa')
    assert main(['verify', source, '-o', str(report_path)]) == 0
    lines = report_path.read_text(encoding='utf-8').splitlines()
    assert len(lines) == 4
    assert sum('dev_flag=true ok ' in line for line in lines) == 2
    assert sum('dev_flag=false prefix-match ' in line for line in lines) == 2


def test_literal_consumed_by_folded_branch_is_skipped():
    from nexus_deobfuscator.flow import FlowGraph

    program = _branch_program()
    program.instructions[0].operation = 'PUSH_TRUE'
    assert FlowGraph(program).start == 4
    program.instructions[0].operation = 'PUSH_FALSE'
    assert FlowGraph(program).start == 2


def _loop_program(work_operand):
    """while p1 do if p1 then <constant; pop> break end end return"""
    return Prototype(
        identifier='loop', seed=0, flags=0, opcode_bias=0, opcode_inverse=1,
        opcode_salt=0, parameters=[b'1'], constants=[1], entry=0,
        instructions=[
            _instruction(0, 1, 1, 0, 'LOAD_NAME', stack_pop=0, stack_push=1, operand_mode='name'),
            _instruction(1, 2, 12, 7, 'CONDITIONAL_JUMP', stack_pop=1, stack_push=0,
                         control_flow='conditional-branch', branch_when='false'),
            _instruction(2, 3, 1, 0, 'LOAD_NAME', stack_pop=0, stack_push=1, operand_mode='name'),
            _instruction(3, 0, 12, 4, 'CONDITIONAL_JUMP', stack_pop=1, stack_push=0,
                         control_flow='conditional-branch', branch_when='true'),
            _instruction(4, 5, 1, 0, 'LOAD_NAME', stack_pop=0, stack_push=1, operand_mode='name'),
            _instruction(5, 6, 2, 0, 'POP', stack_pop=1, stack_push=0),
            _instruction(6, 7, 6, work_operand, 'JUMP', stack_pop=0, stack_push=0,
                         control_flow='jump'),
            _instruction(7, 8, 8, 0, 'RETURN_RANGE', stack_pop=None, stack_push=0,
                         control_flow='return'),
        ],
        section_checksums=CHECKSUMS,
    )


def test_code_before_break_joins_the_loop_body():
    from nexus_deobfuscator.flow import FlowGraph

    loop = FlowGraph(_loop_program(7)).loops[0]
    assert loop.follow == 7
    assert 4 in loop.body and 7 not in loop.body


def test_declaration_captured_by_its_own_initializer_stays_separate():
    from nexus_deobfuscator.decompiler import _merge_declarations
    from nexus_deobfuscator.tree import (
        Assign, Call, Closure, Function, Global, LocalDecl, Return, Var, VarRef, VarTarget)

    var = Var('conn', 'local', None)
    closure = Closure(Function([], False, [Return([VarRef(var)])], 'child'))
    body = [LocalDecl([VarTarget(var)], []),
            Assign([VarTarget(var)], [Call(Global(b'connect'), [closure])]),
            Return([VarRef(var)])]
    _merge_declarations(body)
    assert [type(item) for item in body] == [LocalDecl, Assign, Return]


@pytest.mark.parametrize('last_key, expected', [
    (1, '{[1] = "a", [2] = "b", [1] = "c"}'),
    (4, '{"a", "b", [4] = "c"}'),
])
def test_repeated_table_index_keeps_assignment_order(last_key, expected):
    from nexus_deobfuscator.tree import Lit, Printer, Table

    table = Table()
    table.fields = [('key', Lit(1), Lit(b'a')), ('key', Lit(2), Lit(b'b')),
                    ('key', Lit(last_key), Lit(b'c'))]
    assert Printer('luau').expr(table, 0) == expected
