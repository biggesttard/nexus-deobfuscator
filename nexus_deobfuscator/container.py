"""Bytecode container parser: stage 3 of the deobfuscation pipeline.

A bounded, fully checked reader for the decoded container. Every prototype
consists of a seed and five tagged, encrypted, checksummed sections holding
its metadata, parameters, constants, instructions and children. Instructions
carry next-PC links and per-instruction guards, and child prototypes nest
recursively.

Strict mode rejects any checksum or guard failure; ``salvage`` mode records
section checksum failures but still enforces instruction guards.

Input:  decoded container bytes and the ``Wrapper``.
Output: the root ``Prototype`` tree (see ``model``).
"""

import hashlib
import itertools
import math
from .errors import RecoveryError
from .wrapper import U32
from .model import Instruction, Prototype

MOD = 0xfffffd
PERMUTATIONS = list(itertools.permutations(range(3)))


class Reader:
    def __init__(self, blob, label='container'):
        self.blob, self.pos, self.label = blob, 0, label

    def varint(self):
        value = 0
        for shift in range(0, 35, 7):
            byte = self.read(1)[0]
            value += (byte & 127) << shift
            if byte < 128:
                if value >= 2**35:
                    raise RecoveryError(f'{self.label}: varint overflow')
                return value
        raise RecoveryError(f'{self.label}: overlong varint at {self.pos}')

    def read(self, size):
        if size < 0 or self.pos + size > len(self.blob):
            raise RecoveryError(f'{self.label}: truncated read at byte {self.pos} ({size} requested)')
        result = self.blob[self.pos:self.pos + size]
        self.pos += size
        return result

    def string(self):
        size = self.count(16 * 1024 * 1024, 'string bytes')
        return self.read(size)

    def count(self, limit, what):
        value = self.varint()
        if value > limit:
            raise RecoveryError(f'{self.label}: {what} exceeds limit {limit}')
        return value

    def finish(self):
        if self.pos != len(self.blob):
            raise RecoveryError(f'{self.label}: {len(self.blob) - self.pos} trailing bytes')


def tag(seed, section):
    return ((section + 1) * (seed % 250 + 1) + seed // 251 % 251) % 251 + 1


def decrypt_section(blob, seed, section):
    state = (seed + (section + 1) * 0x9e3779b9) % U32
    inc = (911 + (section + 1) * 3571 + seed % 65521) % U32
    output = bytearray(len(blob))
    for index, value in enumerate(blob):
        state = (state * 65599 + inc) % U32
        output[index] = (value - state // 65536 % 256 - index * (section + 3) % 251) % 256
    return bytes(output)


def checksum(blob, seed, section):
    a, b = seed % 65520 + 1, section % 65520 + 1
    mode = seed % 3
    for index, value in enumerate(blob, 1):
        a = (a + value + (index - 1) % 251 + (index * (section + 3) % 251 if mode == 2 else 0)) % 65521
        b = (b + a + (index * (section + 1) % 251 if mode == 1 else value * (section + 1) % 251 if mode == 2 else 0)) % 65521
    return b * 65536 + a


def constant(reader, seed, index, key):
    kind, mode, state = reader.varint(), reader.count(3, 'constant mode'), reader.varint()
    blob = reader.string()
    derived = (seed + (index + 1) * 2654435761) % U32
    mul, inc, shift, step = [
        (65599, 17 + derived % 65521, 16, 1),
        (31337, 97 + derived % 32749, 8, 3),
        (131071, 193 + derived % 16381, 0, 7),
        (8191, 389 + derived % 8191, 16, 11),
    ][mode]
    output = bytearray(len(blob))
    for offset, byte in enumerate(blob):
        state = (state * mul + inc) % U32
        mask = state % 251 if shift == 0 else state // 2**shift % 256
        output[offset] = (byte - mask - offset * step % 251) % 256
    if mode == 3:
        output.reverse()
    state = (key + seed + (index + 1) * 2654435761) % U32
    inc = (40503 + (index + 1) * 3571 + key % 65521) % U32
    for offset, byte in enumerate(output):
        state = (state * 65599 + inc) % U32
        output[offset] = (byte - state // 65536 % 256) % 256
    if kind == tag((seed + 0xa53c91e7) % U32, 13):
        try:
            text = output.decode('ascii').strip()
            value = float.fromhex(text) if '0x' in text.lower() else float(text)
            return int(value) if math.isfinite(value) and value.is_integer() and abs(value) < 2**53 else value
        except (ValueError, UnicodeError) as exc:
            raise RecoveryError('Invalid numeric constant') from exc
    if kind != tag((seed + 0xa53c91e7) % U32, 7):
        raise RecoveryError('Unknown constant tag')
    return bytes(output)


def instruction_mask(seed, pc, field, mode, cipher):
    value = (seed + (pc + 1) * 7919 + (field + 1) * 104729 + mode * 130363) % U32
    value = (value * 65599 + 31337 + (pc + 1) * 104729 + (field + 1) * 911 + mode * 3571) % U32
    if cipher == 1:
        value = (value + (pc + 1) * (field + 1) * 41 + 9719) % U32
    elif cipher == 2:
        value = (value * 257 + 65521 + (pc + 1) * 113 + field * 97) % U32
    return value % MOD


def guard(seed, pc, raw):
    a, b, c = [x % 253 for x in raw]
    s, p = seed % 253, (pc + 1) % 253
    factors = [(37, 71, 101, 5, 13), (19, 113, 47, 7, 31), (83, 23, 59, 17, 11)][seed % 3]
    value = sum(x * y for x, y in zip((a, b, c, s, p), factors)) % 253
    return (value + s + (pc + 1) * 17 % 253) % 253


def parse_container(blob, wrapper, *, max_instructions=3_000_000, max_prototypes=100_000,
                    strict_checksums=True):
    reader = Reader(blob)
    if reader.read(4) != wrapper.signature or reader.varint() != 75:
        raise RecoveryError('Invalid container header or version marker')
    totals = {'instructions': 0, 'prototypes': 0}

    def prototype(cursor, identifier, depth):
        totals['prototypes'] += 1
        if depth > 100 or totals['prototypes'] > max_prototypes:
            raise RecoveryError('Prototype nesting/count limit exceeded')
        seed = cursor.varint()
        if seed >= U32 or cursor.varint() != 5:
            raise RecoveryError('Expected seed and five sections')
        sections = {}
        section_checksums = {}
        for _ in range(5):
            section_tag, encrypted, expected = cursor.varint(), cursor.string(), cursor.varint()
            candidates = [x for x in range(5) if tag(seed, x) == section_tag]
            if len(candidates) != 1 or candidates[0] in sections:
                raise RecoveryError('Unknown or duplicate section tag')
            section = candidates[0]
            plain = decrypt_section(encrypted, seed, section)
            actual = checksum(plain, seed, section)
            valid = actual == expected
            section_checksums[section] = {
                'expected': expected, 'actual': actual, 'valid': valid,
                'length': len(plain),
            }
            if not valid and strict_checksums:
                raise RecoveryError(
                    f'{identifier}: section {section} checksum mismatch '
                    f'(expected={expected}, actual={actual}, bytes={len(plain)})'
                )
            sections[section] = Reader(plain, f'{identifier}/section{section}')
        meta = sections[0]
        flags, bias, inverse, salt = [meta.varint() for _ in range(4)]
        params_reader, const_reader = sections[1], sections[2]
        parameters = [constant(params_reader, seed, index, wrapper.constant_key)
                      for index in range(params_reader.count(100_000, 'parameters'))]
        constants = [constant(const_reader, seed, index, wrapper.constant_key)
                     for index in range(const_reader.count(2_000_000, 'constants'))]
        code = sections[3]
        cipher, count, entry = code.count(2, 'instruction cipher'), code.count(max_instructions, 'instructions'), code.varint()
        totals['instructions'] += count
        if totals['instructions'] > max_instructions or (entry >= count if count else entry != 0):
            raise RecoveryError('Instruction budget exceeded or entry PC invalid')
        instructions = []
        for pc in range(count):
            perm = code.count(11, 'operand permutation')
            unordered = [code.varint() for _ in range(3)]
            ordered = [0, 0, 0]
            for index, slot in enumerate(PERMUTATIONS[perm % 6]):
                ordered[slot] = unordered[index]
            raw = tuple((value - instruction_mask(seed, pc, field, perm // 6, cipher)) % MOD
                        for field, value in enumerate(ordered))
            if perm % 3 == 0:
                code.varint()  # Deliberately ignored padding word in the wrapper.
            expected = code.count(252, 'instruction guard')
            if raw[0] > count or guard(seed, pc, raw) != expected:
                raise RecoveryError(f'{identifier}: invalid next PC/guard at PC {pc}')
            header = (wrapper.opcode_header + sum(wrapper.signature)) % 253
            opcode = ((raw[1] - (header + pc * wrapper.opcode_pc_multiplier) % 253
                       - bias - ((pc % 11)**2 + salt)) * inverse) % 253
            instructions.append(Instruction(pc, raw[0], opcode, raw[2], raw, expected))
        children_reader = sections[4]
        children = []
        child_errors = []
        for index in range(children_reader.count(max_prototypes, 'children')):
            try:
                child_blob = children_reader.string()
            except RecoveryError as exc:
                if strict_checksums:
                    raise
                remaining = children_reader.blob[children_reader.pos:]
                child_errors.append({'index': index, 'bytes': len(remaining),
                                     'sha256': hashlib.sha256(remaining).hexdigest(),
                                     'error': str(exc)})
                children_reader.pos = len(children_reader.blob)
                break
            child_reader = Reader(child_blob, f'{identifier}.{index}')
            try:
                child = prototype(child_reader, f'{identifier}.{index}', depth + 1)
                child_reader.finish()
                children.append(child)
            except RecoveryError as exc:
                if strict_checksums:
                    raise
                child_errors.append({'index': index, 'bytes': len(child_blob),
                                     'sha256': hashlib.sha256(child_blob).hexdigest(),
                                     'error': str(exc)})
        for section in sections.values():
            section.finish()
        return Prototype(identifier, seed, flags, bias, inverse, salt, parameters, constants,
                          entry, instructions, children, section_checksums, child_errors)

    root = prototype(reader, '0', 0)
    if reader.pos != len(reader.blob):
        if strict_checksums:
            reader.finish()
        trailing = reader.blob[reader.pos:]
        root.child_errors.append({'index': 'trailing', 'bytes': len(trailing),
                                  'sha256': hashlib.sha256(trailing).hexdigest(),
                                  'error': f'{len(trailing)} unparsed trailing container bytes'})
    return root
