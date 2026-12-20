"""Luau type declarations inside Nexus wrapper functions."""

import pytest

from nexus_deobfuscator.syntax import normalize_luau, parse


@pytest.mark.parametrize('alias', ['type xK89=number', 'type _flag = boolean;', 'type T = string'])
def test_factory_type_alias(alias):
    source = f'return {{f=function(d) {alias} if d<=0b1 then return type(d) end end}}'
    normalized = normalize_luau(source)
    assert ' '.join(normalized.split()).replace(' ;', '') == (
        'return {f=function(d) if d<=1 then return type(d) end end}')
    parse(normalized)


def test_alias_like_text_is_preserved():
    source = '''-- type Foo=number
local payload = "type Bar=string"
local other = [=[type Baz=boolean]=]
local type x=number
return type(x)'''
    assert normalize_luau(source) == source


@pytest.mark.parametrize('rhs', ['numberValue', 'number | string', 'boolean?', 'string & T'])
def test_no_partial_alias_removal(rhs):
    source = f'type T = {rhs}'
    assert normalize_luau(source) == source
