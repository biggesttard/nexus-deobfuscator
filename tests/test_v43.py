"""Static regression tests for the NexusServices v4.3 loader."""

from pathlib import Path

import pytest

from nexus_deobfuscator.container import parse_container
from nexus_deobfuscator.decompiler import render_structured
from nexus_deobfuscator.decoder import decode
from nexus_deobfuscator.errors import RecoveryError
from nexus_deobfuscator.syntax import normalize_luau
from nexus_deobfuscator.wrapper import extract


def test_luau_literals_preserve_strings_comments_and_identifiers():
    protected = """-- 0XAB
local v0xff = {'0b11', "0X4_2", [=[local a:number=0b01]=]}"""
    assert normalize_luau(protected + '\nlocal n:number=0B1_0+0Xf_F+1_000') == (
        protected + '\nlocal n=2+255+1000')


def test_boolean_locals_in_factory_preserve_payload_and_comments():
    prefix = """-- local flag:boolean=true
local payload = "local flag:boolean=false"
return {factory=function(self) """
    assert normalize_luau(prefix + 'local flag:boolean=true return flag end}') == (
        prefix + 'local flag=true return flag end}')
    assert normalize_luau('local ready : boolean = false') == 'local ready = false'


@pytest.mark.parametrize('sample, genuine', [
    ('nexus_v4_3', 5),
    ('nexus_v4_3_task_loop', 3),
])
def test_factory_with_six_payloads(sample, genuine):
    project = Path(__file__).parents[1]
    wrapper = extract((project / 'samples' / f'{sample}.lua').read_text(encoding='utf-8'))
    assert len(wrapper.payloads) == 6
    assert wrapper.genuine_variant == genuine

    for index in range(len(wrapper.payloads)):
        decoded = decode(wrapper, index)
        assert 'zstandard' not in decoded.stages
        root = parse_container(decoded.data, wrapper, strict_checksums=True)
        assert not any(proto.child_errors for proto in root.walk())
        if index == wrapper.genuine_variant:
            expected = (project / 'outputs' / f'{sample}.luau').read_text(encoding='utf-8')
            assert render_structured(root, wrapper) == expected

    for index in (-1, 6):
        with pytest.raises(RecoveryError):
            decode(wrapper, index)
