"""Remote key layer: newer v4.3 wrappers fetch a per-script key before decoding.

The loader requests a short hex string from the wrapper's key URL
(``https://obfuscating.lol/k?b=<id>``) and subtracts a rolling per-byte mask
derived from it before applying the usual payload transforms::

    for i = 1, #payload do
        local mask = (key[((i-1) % 16) + 1] + ((i-1) * STEP) % 256) % 256
        payload[i] = string.char((payload:byte(i) - mask) % 256)
    end

Later builds append more hex to the response: the real last bytes of the
payload, which replace the placeholder bytes shipped in the script before the
mask is removed.

Without the key the payload fails its Adler-32 check. Fetching is opt-in:
decoding stays static unless the caller supplies a key or asks for a fetch.

The key server rejects requests whose User-Agent does not identify a Roblox
client, so :func:`fetch_key` sends the same User-Agent that ``game:HttpGet``
and ``HttpService:GetAsync`` use.
"""

import re
import urllib.error
import urllib.request

from .errors import RecoveryError

MAX_RESPONSE = 1024 * 1024
# The key server only serves requests that name Roblox in the User-Agent.
ROBLOX_USER_AGENT = 'Roblox/WinInet'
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


def tail_bytes(value):
    """Return the payload bytes that follow the 16 key bytes, if any."""
    if isinstance(value, (bytes, bytearray)):
        return bytes(value[16:])
    text = value.strip()[32:]
    if len(text) % 2:
        raise RecoveryError('Remote key payload tail has an odd number of characters')
    return bytes.fromhex(text)


def apply_tail(blob, tail):
    """Replace the end of the transport payload; like the loader, skip an oversized tail."""
    if not tail or len(tail) > len(blob):
        return blob
    return blob[:-len(tail)] + tail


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
    """Fetch the remote key over HTTP(S). Returns the whole hex response, tail included."""
    if not re.match(r'^https?://', url or ''):
        raise RecoveryError('Remote key URL must use http or https')
    request = urllib.request.Request(url, headers={'User-Agent': ROBLOX_USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(MAX_RESPONSE + 1)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise RecoveryError(f'Cannot fetch remote key from {url}: {exc}') from exc
    if len(raw) > MAX_RESPONSE:
        raise RecoveryError('Remote key response is too long')
    try:
        text = raw.decode('ascii').strip()
    except UnicodeDecodeError as exc:
        raise RecoveryError('Remote key response is not ASCII') from exc
    if not _HEX.fullmatch(text):
        raise RecoveryError('Remote key response is not a hexadecimal key')
    return text.lower()
