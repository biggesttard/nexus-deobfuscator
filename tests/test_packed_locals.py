"""Static folding of packed numeric locals in wrapper loops."""

import pytest

from nexus_deobfuscator.errors import RecoveryError
from nexus_deobfuscator.syntax import parse
from nexus_deobfuscator.wrapper import affine, floor_divisor, transform_locals


def test_packed_transform_constants():
    body = parse(r'''
        local state = 42
        local data = "\000\255\128\001\032"
        local step = data:byte(2) * 256 + data:byte(3)
        local offset = data:byte(4)
        local divisor = data:byte(5)
        for i = 1, 10 do
            state = (state * step + offset) % 4294967296
            local mask = math.floor(state / divisor)
        end
    ''').body.body
    env = transform_locals(body, len(body) - 1, 'state')
    assert env.pop('state') == 42
    loop = body[-1]
    assert affine(loop.body.body[0].values[0], 'state', env) == (65408, 1)
    assert floor_divisor(loop, 'state', env) == 32


@pytest.mark.parametrize('expr', ['data:byte(0)', 'data:byte(2)', 'data:other(1)', 'unknown:byte(1)'])
def test_invalid_packed_reads(expr):
    body = parse(r'local state=1 local data="\255" local step=' + expr).body.body
    with pytest.raises(RecoveryError):
        transform_locals(body, len(body), 'state')
