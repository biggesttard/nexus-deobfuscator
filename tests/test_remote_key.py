"""Regressions for newer v4.3 wrappers: buffer transport, integrity string, remote key."""

import io
import json
import re
from pathlib import Path
from urllib.error import URLError

import pytest

from nexus_deobfuscator.cli import main
from nexus_deobfuscator.container import parse_container
from nexus_deobfuscator.decoder import decode
from nexus_deobfuscator.decompiler import render_structured
from nexus_deobfuscator.errors import RecoveryError
from nexus_deobfuscator.handlers import _derive_helpers, analyze_handler, bind_handlers
from nexus_deobfuscator.remote_key import (
    MAX_RESPONSE, apply_key, apply_tail, fetch_key, normalize_key, tail_bytes)
from nexus_deobfuscator.wrapper import _remote_key_tail, extract
from nexus_deobfuscator.syntax import _lua_int, parse

PROJECT = Path(__file__).parents[1]
SAMPLES = {
    'nexus_remote_key.lua': (
        '95786e11d5cb20eea98c97be570fc4eb', 31,
        'https://obfuscating.lol/k?b=o0lsbkrfn8'),
    'nexus_remote_key_alt.lua': (
        '5ba43ee29b3f600eeddb37cffed4a8b4', 237,
        'https://obfuscating.lol/k?b=jmu6qvrv75'),
}


def _wrapper(name):
    return extract((PROJECT / 'samples' / name).read_text(encoding='utf-8'))


@pytest.mark.parametrize('name', SAMPLES)
def test_remote_key_wrapper_metadata(name):
    key, step, url = SAMPLES[name]
    wrapper = _wrapper(name)
    assert wrapper.transport == 'buffer'
    assert len(wrapper.payloads) == 1 and isinstance(wrapper.payloads[0], bytes)
    assert wrapper.genuine_variant == 0
    assert wrapper.key_url == url
    assert wrapper.key_step == step
    assert wrapper.integrity_bytes and wrapper.integrity_bytes[:4] == b'NXW1'
    assert wrapper.integrity_byte_multiplier == wrapper.integrity_multiplier


@pytest.mark.parametrize('name', SAMPLES)
def test_remote_key_decode_and_output(name):
    key, step, url = SAMPLES[name]
    wrapper = _wrapper(name)

    with pytest.raises(RecoveryError, match='remote key'):
        decode(wrapper, 0)
    with pytest.raises(RecoveryError, match='Adler checksum mismatch'):
        decode(wrapper, 0, key='00' * 16)

    decoded = decode(wrapper, 0, key=key)
    assert decoded.stages['remote_key']['length'] == len(wrapper.payloads[0])
    assert decoded.rolling_matches
    root = parse_container(decoded.data, wrapper, strict_checksums=True)
    assert bind_handlers(root, wrapper) == []
    helpers = _derive_helpers(wrapper)
    semantics = [analyze_handler(handler, helpers) for handler in wrapper.handlers.values()]
    assert semantics and all(item.operation not in {'', 'UNCLASSIFIED', 'TABLE_OR_SCOPE'}
                             for item in semantics)
    expected = (PROJECT / 'outputs' / f'{Path(name).stem}.luau').read_text(encoding='utf-8')
    assert render_structured(root, wrapper) == expected


def test_remote_key_samples_recover_the_same_script():
    outputs = []
    for name, (key, _, _) in SAMPLES.items():
        wrapper = _wrapper(name)
        root = parse_container(decode(wrapper, 0, key=key).data, wrapper)
        outputs.append(render_structured(root, wrapper))
    assert outputs[0] == outputs[1]
    assert 'while not false do' not in outputs[0]


def test_normalize_key_and_apply_key():
    assert normalize_key('AB' * 16) == bytes.fromhex('ab' * 16)
    assert normalize_key('cd' * 16 + 'ef' * 8) == bytes.fromhex('cd' * 16)
    assert normalize_key(bytes(range(16))) == bytes(range(16))
    for bad in ('', 'zz' * 16, 'ab' * 15, 123):
        with pytest.raises(RecoveryError):
            normalize_key(bad)

    blob = bytes(range(64))
    step = 31
    masked = bytes((value + ((i % 16) + (i * step) % 256) % 256) % 256
                   for i, value in enumerate(blob))
    assert apply_key(masked, bytes(range(16)), step) == blob
    for bad_step in (0, 256, -1):
        with pytest.raises(RecoveryError):
            apply_key(blob, bytes(16), bad_step)


def test_tail_bytes_and_apply_tail():
    assert tail_bytes('ab' * 16) == b''
    assert tail_bytes(' ' + 'ab' * 16 + '0102ff\n') == b'\x01\x02\xff'
    assert tail_bytes(bytes(range(20))) == bytes(range(16, 20))
    with pytest.raises(RecoveryError, match='odd'):
        tail_bytes('ab' * 16 + 'c')
    assert apply_tail(b'abcdef', b'XY') == b'abcdXY'
    assert apply_tail(b'abc', b'') == b'abc'
    assert apply_tail(b'abc', b'WXYZ') == b'abc'


TAIL_BLOCK = (
    'local hs=gy:sub(33) if #hs>0 then local hr={} local cp=table.concat(hr) '
    'if #cp<=#eq then eq=eq:sub(1,#eq-#cp)..cp end end')


def test_remote_key_tail_detection():
    assert _remote_key_tail(parse(TAIL_BLOCK).body, 'gy') is True
    assert _remote_key_tail(parse('local hf={}').body, 'gy') is False
    with pytest.raises(RecoveryError, match='payload tail'):
        _remote_key_tail(parse(TAIL_BLOCK.replace('..cp', '..hs')).body, 'gy')


def _newer_layout(name):
    """Rewrite a sample to the newer layout: padded seeds and a server-side payload tail."""
    text = (PROJECT / 'samples' / name).read_text(encoding='utf-8')
    wrapper = extract(text)
    assert not wrapper.key_tail
    seed = wrapper.seeds[0]
    text, count = re.subn(
        r'(=\s*\{\s*)(0[xX][\da-fA-F_]+|0[bB][01_]+|\d[\d_]*)(\s*\})',
        lambda m: f'{m[1]}{m[2]},12345{m[3]}' if _lua_int(m[2]) == seed else m[0], text)
    assert count
    return text, wrapper


@pytest.mark.parametrize('name', SAMPLES)
def test_padded_seed_table(name):
    text, original = _newer_layout(name)
    assert ',12345}' in text
    assert extract(text).seeds == original.seeds


def test_decode_uses_payload_tail():
    name = 'nexus_remote_key.lua'
    key = SAMPLES[name][0]
    wrapper = _wrapper(name)
    expected = decode(wrapper, 0, key=key).data
    payload = wrapper.payloads[0]
    wrapper.payloads[0] = payload[:-24] + bytes(24)
    wrapper.key_tail = True
    assert decode(wrapper, 0, key=key + payload[-24:].hex()).data == expected
    with pytest.raises(RecoveryError, match='Adler checksum mismatch'):
        decode(wrapper, 0, key=key)


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def test_fetch_key_reads_hex_response(monkeypatch):
    seen = {}

    def fake_urlopen(request, timeout):
        seen['url'] = request.full_url
        seen['timeout'] = timeout
        seen['user_agent'] = request.get_header('User-agent')
        return _Response(b' 5BA43EE29B3F600EEDDB37CFFED4A8B4\r\n')

    monkeypatch.setattr('nexus_deobfuscator.remote_key.urllib.request.urlopen', fake_urlopen)
    url = 'https://obfuscating.lol/k?b=jmu6qvrv75'
    assert fetch_key(url, timeout=5) == '5ba43ee29b3f600eeddb37cffed4a8b4'
    assert seen['url'] == url and seen['timeout'] == 5
    # The key server turns away anything that does not identify as Roblox.
    assert 'roblox' in seen['user_agent'].lower()


def test_fetch_key_keeps_payload_tail(monkeypatch):
    response = b'AB' * 16 + b'0F' * 100
    monkeypatch.setattr('nexus_deobfuscator.remote_key.urllib.request.urlopen',
                        lambda request, timeout: _Response(response))
    assert fetch_key('https://example.test/k?b=x') == response.decode().lower()


@pytest.mark.parametrize('response,pattern', [
    (b'not hex at all but long enough to reach the size check!', 'hexadecimal'),
    (b'abc', 'hexadecimal'),
    (b'a' * (MAX_RESPONSE + 1), 'too long'),
    (b'\xff' * 32, 'ASCII'),
])
def test_fetch_key_rejects_bad_responses(monkeypatch, response, pattern):
    monkeypatch.setattr('nexus_deobfuscator.remote_key.urllib.request.urlopen',
                        lambda request, timeout: _Response(response))
    with pytest.raises(RecoveryError, match=pattern):
        fetch_key('https://example.test/k?b=x')


def test_fetch_key_rejects_bad_url_and_network_errors(monkeypatch):
    with pytest.raises(RecoveryError, match='http'):
        fetch_key('file:///etc/passwd')

    def fail(request, timeout):
        raise URLError('offline')

    monkeypatch.setattr('nexus_deobfuscator.remote_key.urllib.request.urlopen', fail)
    with pytest.raises(RecoveryError, match='Cannot fetch remote key'):
        fetch_key('https://example.test/k?b=x')


@pytest.mark.parametrize('name', SAMPLES)
def test_cli_remote_key_commands(tmp_path, capsys, monkeypatch, name):
    key, _, url = SAMPLES[name]
    source = str(PROJECT / 'samples' / name)
    output = tmp_path / 'out.luau'
    inspection = tmp_path / 'inspect.json'

    assert main(['decompile', source, '--strict', '-o', str(output)]) == 2
    assert 'remote key' in capsys.readouterr().err

    assert main(['decompile', source, '--key', key, '--strict', '-o', str(output)]) == 0
    expected = (PROJECT / 'outputs' / f'{Path(name).stem}.luau').read_text(encoding='utf-8')
    assert output.read_text(encoding='utf-8') == expected

    assert main(['inspect', source, '-o', str(inspection)]) == 0
    document = json.loads(inspection.read_text(encoding='utf-8'))
    assert document['remote_key_required'] is True
    assert document['remote_key_url'] == url
    assert document['remote_key_step'] == SAMPLES[name][1]

    fetched = tmp_path / 'fetched.luau'
    monkeypatch.setattr('nexus_deobfuscator.cli.fetch_key', lambda target: key)
    assert main(['decompile', source, '--fetch-key', '--strict', '-o', str(fetched)]) == 0
    assert fetched.read_text(encoding='utf-8') == expected
    assert f'fetched remote key {key}' in capsys.readouterr().err


def test_cli_key_options_reject_non_key_wrapper(tmp_path, capsys):
    source = str(PROJECT / 'samples' / 'nexus_v4_3.lua')
    assert main(['inspect', source]) == 0
    assert main(['decompile', source, '--fetch-key', '-o', str(tmp_path / 'x.luau')]) == 2
    assert 'does not use a remote key' in capsys.readouterr().err
