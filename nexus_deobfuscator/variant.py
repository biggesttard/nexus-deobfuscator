"""Variant selector: stage 2 of the deobfuscation pipeline.

Selects the genuine payload copy the way the wrapper does at load time.

A wrapper carries multiple encoded copies of the program. Only one is genuine; the other
copies decode cleanly (every checksum and guard passes) but are decoys whose string
constants were sabotaged one character at a time (``"Hvmanoid"``, ``"RunSerwice"``,
``" Instance"``). The loader picks a copy from an environment fingerprint::

    local A do
        local B, C = {}, {}
        C = setmetatable({}, {__newindex = B}); C[1] = SEED; A = B[1]
        ... -- a metatable sanity check that bumps A when hooked
        local Q = INIT
        local x
        x = (<environment probe>) and 1 or 0; Q = (Q * MUL + x * W) % MOD
        ...
        A = (A + Q * K) % 2^32
    end
    local F = (A % 3) + 1

Every probe (``tostring(nil) == "nil"``, NaN ~= NaN, ``#{1, 2, 3} == 3``, ...) holds in
an unmodified Lua/Luau environment, so the genuine index is computed statically with
each probe taken as 1. Nothing from the wrapper is executed.
"""

import re

_NUM = r'(0x[0-9a-fA-F]+|\d+)'


def _num(text):
    return int(text, 16) if text.lower().startswith('0x') else int(text)


def genuine_variant(text, count=3):
    """Return the 0-based index for the supplied copy count, or None if not recognised."""
    # Payload strings are huge; drop them so the regexes stay fast.
    text = re.sub(r'"[^"\n]{20000,}"', '""', text)
    head = re.search(
        r'local (\w+) do local (\w+),(\w+)=\{\},\{\}\3=setmetatable\(\{\},\{__newindex=\2\}\)'
        r'\3\[' + _NUM + r'\]=' + _NUM + r' \1=\2\[' + _NUM + r'\]', text)
    if head is None:
        return None
    accumulator, seed = head.group(1), _num(head.group(5))
    block_end = re.search(r'\bend local \w+=\(' + re.escape(accumulator) + r'%\(?' + _NUM
                          + r'\)?\)\+' + _NUM, text[head.end():])
    if block_end is None or _num(block_end.group(1)) != count or _num(block_end.group(2)) != 1:
        return None
    block = text[head.end():head.end() + block_end.end()]
    init = re.search(r'local (\w+)=' + _NUM + r' local (\w+)[ ;]', block)
    if init is None:
        return None
    mix, probe = init.group(1), init.group(3)
    value = _num(init.group(2))
    updates = list(re.finditer(
        re.escape(mix) + r'=\(' + re.escape(mix) + r'\*' + _NUM + r'\+' + re.escape(probe)
        + r'\*' + _NUM + r'\)%' + _NUM, block))
    probes = re.findall(r'\b' + re.escape(probe) + r'=\(.*?\)and (?:0x)?0*1 or (?:0x)?0+\b', block)
    if not updates or len(probes) != len(updates):
        return None
    for update in updates:
        multiplier, weight, modulus = map(_num, update.groups())
        value = (value * multiplier + weight) % modulus
    final = re.search(re.escape(accumulator) + r'=\(' + re.escape(accumulator) + r'\+'
                      + re.escape(mix) + r'\*' + _NUM + r'\)%' + _NUM, block)
    if final is None:
        return None
    return (seed + value * _num(final.group(1))) % _num(final.group(2)) % count
