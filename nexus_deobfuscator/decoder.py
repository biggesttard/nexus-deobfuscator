"""Payload decoder: stage 3 of the deobfuscation pipeline.

Turns one encoded payload copy into the raw bytecode container, reimplementing
the loader's transport layers in Python:

  custom base-85 -> optional Zstandard -> arithmetic byte transforms -> index
  permutation -> keyed stream cipher -> Adler-32 check -> post-transforms

Some builds compute the permutation in a producer-specific numeric mode
(signed 32-bit products with a truncating remainder). ``numeric_mode='auto'``
accepts that mode only when the decoded container fully validates.

Input:  a ``Wrapper`` and the index of the payload copy to decode.
Output: ``Decoded`` bytes plus a hash of every intermediate stage.
"""

from dataclasses import dataclass, field
import hashlib
import zlib
import zstandard
from .errors import RecoveryError
from .remote_key import apply_key, apply_tail, normalize_key, tail_bytes
from .wrapper import U32, Wrapper

MAX_PAYLOAD = 16 * 1024 * 1024


@dataclass
class Decoded:
    data: bytes
    variant: int
    stages: dict[str, dict] = field(default_factory=dict)
    rolling_matches: bool = False
    numeric_mode: str = 'lua'
    diagnostics: list[str] = field(default_factory=list)


def base85(text, alphabet):
    if len(text) % 5:
        raise RecoveryError('Base85 payload length is not a multiple of five')
    if len(text) > ((MAX_PAYLOAD + 7) // 4) * 5:
        raise RecoveryError('Base85 payload exceeds 16 MiB decoded limit')
    lookup = {ch: index for index, ch in enumerate(alphabet)}
    result = bytearray()
    for offset in range(0, len(text), 5):
        value = 0
        try:
            for ch in text[offset:offset + 5]:
                value = value * 85 + lookup[ch]
        except KeyError as exc:
            raise RecoveryError(f'Invalid base85 character at group {offset}') from exc
        if value >= U32:
            raise RecoveryError(f'Base85 group overflows u32 at {offset}')
        result.extend(value.to_bytes(4, 'big'))
    if len(result) < 4:
        raise RecoveryError('Missing base85 length header')
    size = int.from_bytes(result[:4], 'big')
    if size > MAX_PAYLOAD or not 0 <= len(result) - size - 4 <= 3:
        raise RecoveryError('Invalid base85 length header/padding')
    return bytes(result[4:4 + size])


def decode(wrapper: Wrapper, variant=0, *, numeric_mode='auto', key=None):
    return decode_with_root(wrapper, variant, numeric_mode=numeric_mode, key=key)[0]


def decode_with_root(wrapper: Wrapper, variant=0, *, numeric_mode='auto', key=None):
    """Return the decoded payload and any strictly validated tree from mode selection."""
    if variant not in range(len(wrapper.payloads)):
        raise RecoveryError(f"Payload variant must be between 0 and {len(wrapper.payloads) - 1}")
    if numeric_mode not in {'auto', 'lua', 'signed32-generator'}:
        raise RecoveryError(f'Unknown numeric mode: {numeric_mode}')
    result = Decoded(b'', variant)

    def stage(label, blob):
        result.stages[label] = {'length': len(blob), 'sha256': hashlib.sha256(blob).hexdigest()}
        return blob

    if wrapper.transport == 'buffer':
        blob = stage('buffer', wrapper.payloads[variant])
    else:
        blob = stage('base85', base85(wrapper.payloads[variant], wrapper.alphabet))
    if blob.startswith(zstandard.FRAME_HEADER):
        try:
            # Streaming caps allocation even when the frame omits its decompressed size.
            with zstandard.ZstdDecompressor().stream_reader(blob) as reader:
                blob = reader.read(MAX_PAYLOAD + 1)
                if len(blob) > MAX_PAYLOAD or reader.read(1):
                    raise RecoveryError('Zstandard output exceeds 16 MiB')
        except zstandard.ZstdError as exc:
            raise RecoveryError(f'Zstandard decoding failed: {exc}') from exc
        stage('zstandard', blob)
    if wrapper.key_step:
        if key is None:
            raise RecoveryError(f'Payload requires the remote key from {wrapper.key_url}; '
                                'supply it with --key HEX or --fetch-key')
        if wrapper.key_tail:
            blob = stage('remote_tail', apply_tail(blob, tail_bytes(key)))
        blob = stage('remote_key', apply_key(blob, normalize_key(key), wrapper.key_step))
    for index, transform in enumerate(wrapper.before):
        blob = stage(f'pre_{index}', transform.apply(blob))
    if not blob or len(blob) != wrapper.lengths[variant]:
        raise RecoveryError('Decoded payload length does not match wrapper metadata')
    mul = wrapper.permutation_multipliers[variant]
    add = wrapper.permutation_addends[variant]
    import math
    if math.gcd(mul, len(blob)) != 1:
        raise RecoveryError('Payload index transform is not a permutation')
    blob = stage('permuted', bytes(blob[(index * mul + add) % len(blob)] for index in range(len(blob))))
    integrity = wrapper.integrity_seed
    for _ in range(12):
        integrity = (integrity * wrapper.integrity_multiplier + 1) % U32
    for value in wrapper.integrity_bytes:
        integrity = (integrity * wrapper.integrity_byte_multiplier + value) % U32
    state = (wrapper.seeds[variant] + integrity) % U32
    stream = bytearray(len(blob))
    for index, value in enumerate(blob):
        state = (state * wrapper.stream_multiplier + wrapper.stream_increment) % U32
        stream[index] = (value - state // 65536 % wrapper.modulus) % wrapper.modulus
    blob = stage('stream', bytes(stream))
    if zlib.adler32(blob) != wrapper.checksums[variant]:
        raise RecoveryError('Stream Adler checksum mismatch')
    stream_blob = blob

    def postprocess(mode):
        current = stream_blob
        stages = {}
        for layer, transform in enumerate(wrapper.after):
            state = transform.seed
            position_at = transform.position_function(mode)
            output = bytearray(len(current))
            for index, value in enumerate(current):
                state = (state * transform.multiplier + transform.increment) % U32
                position = position_at(index)
                output[index] = (value - state // transform.divisor % 256 - position) % 256
            current = bytes(output)
            stages[f'post_{layer}'] = {'length': len(current),
                                      'sha256': hashlib.sha256(current).hexdigest()}
        return current, stages

    result.numeric_mode = 'lua' if numeric_mode == 'auto' else numeric_mode
    blob, stages = postprocess(result.numeric_mode)
    root = None
    if numeric_mode == 'auto':
        # A producer-compatibility candidate is accepted only after full validation,
        # never on a signature, rolling diagnostic, or salvaged child alone.
        from .container import parse_container
        try:
            root = parse_container(blob, wrapper)
        except RecoveryError as original_error:
            candidate, candidate_stages = postprocess('signed32-generator')
            if candidate != blob:
                try:
                    root = parse_container(candidate, wrapper)
                except RecoveryError:
                    pass
                else:
                    blob, stages = candidate, candidate_stages
                    result.numeric_mode = 'signed32-generator'
                    result.diagnostics.append(
                        'Producer compatibility: signed 32-bit position products and '
                        'truncating remainder; all sections and instruction guards validated. '
                        f'Lua arithmetic candidate failed: {original_error}'
                    )
    result.stages.update(stages)
    if blob[:4] != wrapper.signature:
        raise RecoveryError('Container signature mismatch')
    rolling = wrapper.rolling_seed
    for index, value in enumerate(blob):
        rolling = (rolling * 65599 + value + index % 251) % U32
    # This is an unused diagnostic Boolean in these wrappers, not their integrity gate.
    result.rolling_matches = rolling == wrapper.rolling_expected
    result.data = blob
    return result, root
