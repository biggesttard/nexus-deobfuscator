"""Large-input regressions built from checked-in data, without executing Lua."""

from pathlib import Path

import pytest

from nexus_deobfuscator import handlers
from nexus_deobfuscator.cli import main
from nexus_deobfuscator.decoder import base85
from nexus_deobfuscator.errors import RecoveryError
from nexus_deobfuscator.syntax import normalize_luau, parse
from nexus_deobfuscator.wrapper import PostTransform


PROJECT = Path(__file__).parents[1]


def test_multimegabyte_wrapper(tmp_path, monkeypatch):
    # Repeat complete groups so every payload retains its matching metadata.
    # The fingerprint modulo the original six copies must still select copy 5.
    source = (PROJECT / 'samples/nexus_v4_3.lua').read_text(encoding='utf-8')
    repeats = 32
    for name in ('fi', 'fg', 'fh', 'ek', 'en', 'em'):
        start = source.index('local ' + name + '={') + len('local ' + name + '={')
        end = source.index('}local ', start)
        source = source[:start] + ','.join([source[start:end]] * repeats) + source[end:]
    source = source.replace('gi%(0x6)', f'gi%({6 * repeats})', 1)
    assert len(source) > 10 * 1024**2
    path = tmp_path / 'large.lua'
    path.write_text(source, encoding='utf-8')
    output = tmp_path / 'large.luau'

    analyzed = []
    original = handlers.analyze_handler

    def track(body, helpers):
        analyzed.append(id(body))
        return original(body, helpers)

    monkeypatch.setattr(handlers, 'analyze_handler', track)
    assert main(['decompile', str(path), '--strict', '-o', str(output)]) == 0
    assert analyzed and len(analyzed) == len(set(analyzed))
    assert output.read_bytes() == (PROJECT / 'outputs/nexus_v4_3.luau').read_bytes()


@pytest.mark.parametrize('expression', [
    '(i-1)%223', '((i-1)*(i-1))%251', '((i-1)*7+5)%239',
])
@pytest.mark.parametrize('mode', ['lua', 'signed32-generator'])
def test_positions_at_integer_boundaries(expression, mode):
    expr = parse('return ' + expression).body.body[0].values[0]
    transform = PostTransform(0, 0, 0, 1, expr, 'i')
    position = transform.position_function(mode)
    for i in (0, 1, 250, 46340, 46341, 65535, 65536, 2**24 - 1):
        assert position(i) == transform.position(i, mode)


def test_large_strings_do_not_collide_or_rewrite_escapes():
    original = '0B11' * 1024
    literals = {}
    text = normalize_luau(
        'return "__nexus_literal_0", "' + original + '", "' + original + r'\123"',
        literals=literals)
    assert list(literals.values()) == [original]
    assert text.startswith('return "__nexus_literal_0", ')
    assert text.endswith(original + r'\123"')


def test_oversized_base85_rejected_before_decoding(monkeypatch):
    monkeypatch.setattr('nexus_deobfuscator.decoder.MAX_PAYLOAD', 16)
    with pytest.raises(RecoveryError, match='exceeds'):
        base85('!' * 30, '!')


def test_deep_structure_uses_literal_fallback(monkeypatch, capsys):
    from nexus_deobfuscator import cli

    def too_deep(*args, **kwargs):
        raise RecursionError('expression too deep')

    monkeypatch.setattr(cli, '_recover', lambda *args, **kwargs: (None, None, None))
    monkeypatch.setattr(cli, 'render_structured', too_deep)
    monkeypatch.setattr(cli, 'render_lua', lambda *args: 'return 42')
    assert main(['decompile', 'deep.lua']) == 0
    captured = capsys.readouterr()
    assert captured.out == 'return 42'
    assert 'literal translation' in captured.err
    assert main(['decompile', '--strict', 'deep.lua']) == 2
    assert 'nesting' in capsys.readouterr().err


def test_large_statement_list():
    """Grow the validated instruction model without storing a second large fixture."""
    from dataclasses import replace
    from nexus_deobfuscator.cli import _recover
    from nexus_deobfuscator.decompiler import render_structured

    wrapper, _, root = _recover(PROJECT / 'samples/nexus_v4_3.lua', None)
    assert handlers.bind_handlers(root, wrapper) == []

    def instruction(operation, **fields):
        return next(item for item in root.instructions if item.operation == operation
                    and all(getattr(item, key) == value for key, value in fields.items()))

    # Prepend independent print calls to the root, leaving all old PCs intact.
    sequence = [
        replace(instruction('LOAD_NAME'), operand=root.constants.index(b'print')),
        replace(instruction('LOAD_CONSTANT'), operand=root.constants.index(b'NexusServices')),
        instruction('PACK_STACK_RANGE', operand=1),
        instruction('CALL', stack_pop=2, stack_push=1),
        instruction('POP'),
    ]
    old_entry = root.entry
    root.entry = len(root.instructions)
    copies = 10_000
    for _ in range(copies):
        for item in sequence:
            pc = len(root.instructions)
            root.instructions.append(replace(item, pc=pc, next_pc=pc + 1))
    root.instructions[-1].next_pc = old_entry
    actual = render_structured(root, wrapper)
    expected = (PROJECT / 'outputs/nexus_v4_3.luau').read_text(encoding='utf-8')
    header, body = expected.split('\n\n', 1)
    assert actual == header + '\n\n' + 'print("NexusServices")\n' * copies + body
