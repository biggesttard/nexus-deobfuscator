"""Remote key layer: newer v4.3 wrappers fetch a per-script key before decoding.

The loader requests a short hex string from the wrapper's key URL
(``https://obfuscating.lol/k?b=<id>``) and subtracts a rolling per-byte mask
derived from it before applying the usual payload transforms::

    for i = 1, #payload do
        local mask = (key[((i-1) % 16) + 1] + ((i-1) * STEP) % 256) % 256
        payload[i] = string.char((payload:byte(i) - mask) % 256)
    end

Without the key the payload fails its Adler-32 check. Fetching is opt-in:
decoding stays static unless the caller supplies a key or asks for a fetch.
"""

import re
import urllib.error
import urllib.request

from .errors import RecoveryError

_HEX = re.compile(r'[0-9a-fA-F]{32,}')


def normalize_key(value):
    """Accept 16 raw bytes or at least 32 hex characters; return 16 bytes."""
    if isinstance(value, (bytes, bytearray)):
        key = bytes(value)
        if len(key) < 16:
            raise RecoveryError('Remote key must contain at least 16 bytes')
        return key[:16]
    if not isinstance(value, str):
        raise RecoveryError('Remote key must be a hexadecimal string or bytes')
    text = value.strip()
    if not _HEX.fullmatch(text):
        raise RecoveryError('Remote key must be at least 32 hexadecimal characters')
    return bytes.fromhex(text[:32])


def apply_key(blob, key, step):
    """Reverse the loader's keyed mask over the transport payload."""
    if not isinstance(step, int) or not 0 < step < 256:
        raise RecoveryError('Unsupported remote key step')
    output = bytearray(len(blob))
    for index, value in enumerate(blob):
        mask = (key[index % 16] + (index * step) % 256) % 256
        output[index] = (value - mask) % 256
    return bytes(output)


def fetch_key(url, timeout=15):
    """Fetch the remote key over HTTP(S). Only the first 32 hex characters are used."""
    if not re.match(r'^https?://', url or ''):
        raise RecoveryError('Remote key URL must use http or https')
    request = urllib.request.Request(url, headers={'User-Agent': 'nexus-deobfuscator'})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(129)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise RecoveryError(f'Cannot fetch remote key from {url}: {exc}') from exc
    if len(raw) > 128:
        raise RecoveryError('Remote key response is too long')
    try:
        text = raw.decode('ascii').strip()
    except UnicodeDecodeError as exc:
        raise RecoveryError('Remote key response is not ASCII') from exc
    if not _HEX.fullmatch(text):
        raise RecoveryError('Remote key response is not a hexadecimal key')
    return text[:32].lower()
