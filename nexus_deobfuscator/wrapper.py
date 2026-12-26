"""Wrapper parser: stage 1 of the deobfuscation pipeline.

Parses a NexusServices-protected script into a Lua AST and pulls out every
build-specific parameter the loader uses, located by code shape rather than by
the randomised variable names:

  * the encoded payload strings and the custom base-85 alphabet,
  * per-copy seeds, lengths, Adler-32 checksums and permutation keys,
  * the arithmetic byte-transform chain and the integrity/stream constants,
  * the string-cipher key and the per-PC opcode formula,
  * the VM dispatch function and the body of every opcode handler.

Input:  the protected script's source text.
Output: a ``Wrapper`` record consumed by every later stage.
Nothing in the script is executed.
"""

from dataclasses import dataclass, field
import hashlib
import re
from luaparser import astnodes as n
from .errors import RecoveryError
from .variant import genuine_variant
from .syntax import normalize_luau, assignments, integer, name, parse, source, table_numbers, walk

U32 = 2**32


@dataclass
class ByteTransform:
    seed: int
    multiplier: int
    increment: int
    divisor: int
    position_step: int
    sign: int
    scale: int

    def apply(self, blob):
        result = bytearray(len(blob))
        state = self.seed
        for index, value in enumerate(blob, 1):
            state = (state * self.multiplier + self.increment) % U32
            mask = (state // self.divisor % 256 + index * self.position_step) % 256
            result[index - 1] = ((value + self.sign * mask) * self.scale) % 256
        return bytes(result)


@dataclass
class PostTransform:
    seed: int
    multiplier: int
    increment: int
    divisor: int
    position_expression: object = field(repr=False)
    position_index: str

    def position_function(self, mode):
        """Specialize only the exact linear and quadratic forms found in loaders."""
        def index(node):
            return (isinstance(node, n.SubOp) and name(node.left) == self.position_index
                    and isinstance(node.right, n.Number) and node.right.n == 1)

        expr = self.position_expression
        if isinstance(expr, n.ModOp) and isinstance(expr.right, n.Number):
            modulus = expr.right.n
            term = expr.left
            if isinstance(modulus, int) and modulus > 0:
                if index(term):
                    return lambda i: i % modulus
                if isinstance(term, n.MultOp) and index(term.left) and index(term.right):
                    if mode != 'signed32-generator':
                        return lambda i: i * i % modulus

                    def signed_square(i):
                        product = (i * i + 2**31) % U32 - 2**31
                        return product % modulus if product >= 0 else -((-product) % modulus)
                    return signed_square
        return lambda i: self.position(i, mode)

    def position(self, zero_based_index, numeric_mode='lua'):
        return integer(self.position_expression, {self.position_index: zero_based_index + 1},
                       numeric_mode=numeric_mode)


@dataclass
class Wrapper:
    source_hash: str
    payloads: list[str]
    alphabet: str
    seeds: list[int]
    checksums: list[int]
    lengths: list[int]
    permutation_multipliers: list[int]
    permutation_addends: list[int]
    before: list[ByteTransform]
    integrity_seed: int
    integrity_multiplier: int
    stream_multiplier: int
    stream_increment: int
    modulus: int
    after: list[PostTransform]
    signature: bytes
    rolling_seed: int
    rolling_expected: int
    constant_key: int
    dispatch_add: int
    dispatch_modulus: int
    opcode_header: int
    opcode_pc_multiplier: int
    dispatch_function: object = field(repr=False)
    handlers: dict = field(repr=False)
    interpreter: object = field(repr=False)
    body: list = field(repr=False)
    # Payload copy a genuine environment loads; others are decoys (see variant.py).
    genuine_variant: int | None = None
    # Later v4.3 builds mix a byte string into the integrity value after the probes.
    integrity_bytes: bytes = b''
    integrity_byte_multiplier: int = 0
    # Newer builds gate the payload on a key fetched from this URL at load time.
    key_url: str = ''
    key_step: int = 0
    # Later builds also send the real end of the payload after the 32 key characters.
    key_tail: bool = False

    @property
    def transport(self):
        return 'buffer' if self.payloads and isinstance(self.payloads[0], bytes) else 'base85'


def transform_locals(body, pos, state):
    """Resolve the contiguous local declarations from the state seed to its loop."""
    for start in range(pos - 1, -1, -1):
        stmt = body[start]
        if not (isinstance(stmt, n.LocalAssign) and len(stmt.targets) == len(stmt.values) == 1):
            raise RecoveryError('Expected a local post-transform constant')
        if name(stmt.targets[0]) == state:
            break
    else:
        raise RecoveryError('Missing post-transform state')
    env = {}
    for stmt in body[start:pos]:
        target, value = name(stmt.targets[0]), stmt.values[0]
        if target in env or ('bytes', target) in env:
            raise RecoveryError('Ambiguous post-transform constant')
        if isinstance(value, n.String):
            # luaparser UTF-8 encodes high decimal escapes in .s. Use their raw spelling.
            if not re.fullmatch(r'(?:\\[0-9]{3})+', value.raw):
                raise RecoveryError('Unsupported packed constant string')
            try:
                env['bytes', target] = bytes(map(int, value.raw.split('\\')[1:]))
            except ValueError as exc:
                raise RecoveryError('Invalid packed constant byte') from exc
        else:
            env[target] = integer(value, env)
    if state not in env:
        raise RecoveryError('Missing numeric post-transform state')
    return env


def affine(update, state, env=None):
    def at(value):
        return integer(update, {**(env or {}), state: value})

    increment = at(0)
    multiplier = (at(1) - increment) % U32
    for probe in [17, 65535, U32 - 1]:
        if at(probe) != (probe * multiplier + increment) % U32:
            raise RecoveryError('State recurrence is not supported affine u32 arithmetic')
    return multiplier, increment


def floor_divisor(node, state, env=None):
    for part in walk(node):
        if isinstance(part, n.Call) and source(part.func) == 'math.floor':
            arg = part.args[0]
            if type(arg).__name__ == 'FloatDivOp' and name(arg.left) == state:
                divisor = integer(arg.right, env)
                if divisor <= 0:
                    raise RecoveryError('Invalid state-byte extraction divisor')
                return divisor
    raise RecoveryError('Missing state-byte extraction divisor')


def extract_pre(function):
    initial = {name(x.targets[0]): x.values[0] for x in assignments(function.body) if x.values}
    loops = [x for x in function.body.body if isinstance(x, n.Fornum)]
    update = next(x for x in assignments(loops[0].body) if isinstance(x, n.Assign) and isinstance(x.targets[0], n.Name))
    state = name(update.targets[0])
    multiplier, increment = affine(update.values[0], state)
    mask_assignment = next(x for x in assignments(loops[0].body) if x is not update and not any(isinstance(v, n.Call) and source(v.func) == 'string.char' for v in walk(x)))
    mask_expr = mask_assignment.values[0]
    index = name(loops[0].target)
    step = integer(mask_expr, {state: 0, index: 1})
    if integer(mask_expr, {state: 0, index: 2}) != step * 2 % 256:
        raise RecoveryError('Unsupported pre-transform position mask')
    output = next(x for x in walk(function) if isinstance(x, n.Call) and source(x.func) == 'string.char')
    multiply = output.args[0].left
    if type(multiply).__name__ != 'MultOp':
        raise RecoveryError('Unsupported byte transform output')
    sign = 1 if type(multiply.left).__name__ == 'AddOp' else -1
    return ByteTransform(integer(initial[state]), multiplier, increment,
                         floor_divisor(mask_expr, state), step, sign, integer(multiply.right))


def uses_fixed_multiplier(function, multiplier):
    has_unpositioned_subtraction = False
    has_byte_shift = False
    for loop in function.body.body:
        if not isinstance(loop, n.Fornum):
            continue
        for statement in assignments(loop.body):
            if not isinstance(statement, n.Assign) or not statement.values:
                continue
            target = name(statement.targets[0])
            expression = statement.values[0]
            if not (target and type(expression).__name__ == 'ModOp'
                    and type(expression.left).__name__ == 'AddOp'
                    and type(expression.left.left).__name__ == 'MultOp'
                    and name(expression.left.left.left) == target):
                continue
            try:
                fixed = integer(expression.left.left.right) == multiplier
            except RecoveryError:
                fixed = False
            if fixed:
                for part in walk(loop):
                    if not (isinstance(part, n.Call) and source(part.func) == 'math.floor'
                            and type(part.args[0]).__name__ == 'FloatDivOp'):
                        continue
                    try:
                        has_byte_shift = integer(part.args[0].right) == 65536
                    except RecoveryError:
                        continue
                    if has_byte_shift:
                        break
    for call in walk(function):
        if not isinstance(call, n.Call) or source(call.func) != 'string.char':
            continue
        expression = call.args[0]
        if (type(expression).__name__ == 'ModOp'
                and type(expression.left).__name__ == 'SubOp'
                and type(expression.left.left).__name__ in {'Call', 'Invoke'}
                and ':byte' in source(expression.left.left)
                and type(expression.left.right).__name__ != 'SubOp'):
            has_unpositioned_subtraction = True
    return has_byte_shift and has_unpositioned_subtraction


def _string_bytes(node):
    """Bytes of a short literal from its raw spelling (decimal escapes included)."""
    raw = node.raw
    out = bytearray()
    index = 0
    while index < len(raw):
        ch = raw[index]
        if ch != '\\':
            out.extend(ch.encode('utf-8'))
            index += 1
            continue
        digits = re.match(r'\d{1,3}', raw[index + 1:])
        if digits:
            value = int(digits[0])
            if value > 255:
                raise RecoveryError('Invalid decimal string escape')
            out.append(value)
            index += 1 + len(digits[0])
            continue
        escape = raw[index + 1:index + 2]
        simple = {'n': 10, 't': 9, 'r': 13, 'a': 7, 'b': 8, 'f': 12, 'v': 11,
                  '\\': 92, '"': 34, "'": 39}
        if escape not in simple:
            raise RecoveryError(f'Unsupported string escape \\{escape}')
        out.append(simple[escape])
        index += 2
    return bytes(out)


def _is_payload_table(x):
    return (isinstance(x, n.LocalAssign) and x.values
            and isinstance(x.values[0], n.Table) and len(x.values[0].fields) > 0
            and all(isinstance(f.value, n.String) and len(f.value.s) > 1000 for f in x.values[0].fields))


def _integrity_string_loop(loop, strings):
    """Match ``for i=1,#S do A=(A*M+S:byte(i))%4294967296 end``."""
    if not (isinstance(loop, n.Fornum) and len(loop.body.body) == 1
            and isinstance(loop.start, n.Number) and loop.start.n == 1
            and type(loop.stop).__name__ == 'ULengthOP' and name(loop.stop.operand) in strings
            and (loop.step in (None, 1) or (isinstance(loop.step, n.Number) and loop.step.n == 1))):
        return None
    update = loop.body.body[0]
    data = strings[name(loop.stop.operand)]
    if not (isinstance(update, n.Assign) and len(update.targets) == len(update.values) == 1):
        return None
    state, expression = name(update.targets[0]), update.values[0]
    index = name(loop.target)
    if not (type(expression).__name__ == 'ModOp' and type(expression.left).__name__ == 'AddOp'):
        return None
    read = expression.left.right
    if not (isinstance(read, n.Invoke) and name(read.func) == 'byte'
            and name(read.source) == name(loop.stop.operand)
            and len(read.args) == 1 and name(read.args[0]) == index):
        return None
    product = expression.left.left
    if not (type(product).__name__ == 'MultOp' and name(product.left) == state):
        return None
    if integer(expression.right) != U32:
        return None
    return data, integer(product.right)


def _selector_equality(test, selector):
    """Recognise ``sel == V`` and the opaque ``(sel*K+C)//K == V`` with 0 <= C < K."""
    left, right = test.left, test.right
    if isinstance(left, n.Number) and not isinstance(right, n.Number):
        left, right = right, left
    if not isinstance(right, n.Number):
        return None
    if name(left) == selector:
        return integer(right)
    if type(left).__name__ == 'FloorDivOp' and type(left.left).__name__ == 'AddOp':
        product = left.left.left
        if type(product).__name__ == 'MultOp' and name(product.left) == selector:
            try:
                k, c, divisor = integer(product.right), integer(left.left.right), integer(left.right)
            except RecoveryError:
                return None
            if k == divisor and k > 0 and 0 <= c < k:
                return integer(right)
    return None


def _unwrap_do(block):
    """Strip ``do ... end`` blocks that make up a whole handler body."""
    while len(block.body) == 1 and isinstance(block.body[0], n.Do):
        block = block.body[0].body
    return block


_KEY_URL = re.compile(r'https?://[^/\s]+/k\?b=[A-Za-z0-9]+')


def _key_url_in(node):
    """Return the key-endpoint URL from a fetch block, if one is present."""
    for part in walk(node):
        if isinstance(part, n.String):
            try:
                text = part.s.decode('utf-8')
            except UnicodeDecodeError:
                continue
            if _KEY_URL.fullmatch(text):
                return text
    return None


def _key_condition(node):
    """Match ``if K and #K >= 32 then ... end``; return (key name, body)."""
    if not isinstance(node, n.If):
        return None
    match = re.fullmatch(r'(\w+) and #\1 >= (\d+)', source(node.test))
    if not match or int(match[2]) < 32:
        return None
    return match[1], node.body


def _remote_key_step(block, key_var):
    """Read the per-byte mask step from a recognised remote-key application block.

    Layout:
      for i = 1, 16 do K[i] = tonumber(S:sub((i-1)*2+1, (i-1)*2+2), 16) or 0 end
      for i = 1, #P do
        local M = (K[((i-1)%16)+1] + ((i-1)*STEP)%256) % 256
        P[i] = string.char((P:byte(i) - M) % 256)
      end
    """
    loops = [x for x in block.body if isinstance(x, n.Fornum)]
    if len(loops) != 2:
        raise RecoveryError('Unsupported remote key block')
    fill, apply_loop = loops
    fill_text = source(fill.body)
    if not (isinstance(fill.start, n.Number) and fill.start.n == 1
            and isinstance(fill.stop, n.Number) and fill.stop.n == 16
            and f'{key_var}:sub(' in fill_text and 'tonumber(' in fill_text
            and re.search(r',\s*16\s*\)', fill_text)):
        raise RecoveryError('Unsupported remote key hex decoding')
    stop = apply_loop.stop
    if not (isinstance(apply_loop.start, n.Number) and apply_loop.start.n == 1
            and type(stop).__name__ == 'ULengthOP'):
        raise RecoveryError('Unsupported remote key application loop')
    payload = name(stop.operand)
    index = name(apply_loop.target)
    apply_text = source(apply_loop.body)
    if not re.search(r'\(\s*\(\s*' + re.escape(index) + r'\s*-\s*1\s*\)\s*%\s*16\s*\)\s*\+\s*1',
                     apply_text):
        raise RecoveryError('Unsupported remote key mask indexing')
    if not re.search(re.escape(payload) + r':byte\(\s*' + re.escape(index) + r'\s*\)\s*-\s*\w+',
                     apply_text):
        raise RecoveryError('Unsupported remote key application')
    for part in walk(apply_loop.body):
        if (type(part).__name__ == 'ModOp' and isinstance(part.right, n.Number)
                and part.right.n == 256 and type(part.left).__name__ == 'MultOp'):
            factor = part.left
            offset = factor.left
            if (type(offset).__name__ == 'SubOp' and name(offset.left) == index
                    and isinstance(offset.right, n.Number) and offset.right.n == 1
                    and isinstance(factor.right, n.Number) and 0 < factor.right.n < 256):
                return factor.right.n
    raise RecoveryError('Unsupported remote key mask step')


def _remote_key_tail(block, key_var):
    """Whether the key block replaces the payload's end with the response's extra hex.

    Layout, before the mask loop:
      local H = S:sub(33)
      if #H > 0 then
        ... T = the bytes of H ...
        if #T <= #P then P = P:sub(1, #P - #T) .. T end
      end
    """
    extra = [name(x.targets[0]) for x in block.body
             if isinstance(x, n.LocalAssign) and len(x.targets) == len(x.values) == 1
             and re.fullmatch(re.escape(key_var) + r':sub\(\s*33\s*\)', source(x.values[0]))]
    if not extra:
        return False
    for statement in block.body:
        if not (isinstance(statement, n.If)
                and source(statement.test) == f'#{extra[0]} > 0'):
            continue
        for part in walk(statement.body):
            if (isinstance(part, n.Assign) and len(part.targets) == len(part.values) == 1
                    and name(part.targets[0])):
                payload = re.escape(name(part.targets[0]))
                if re.fullmatch(payload + r':sub\(\s*1\s*,\s*#' + payload
                                + r'\s*-\s*#(\w+)\s*\)\s*\.\.\s*\1', source(part.values[0])):
                    return True
    raise RecoveryError('Unsupported remote key payload tail')


def _remote_key(body, payload_at, transforms_at):
    """Find the optional remote-key fetch and application before the transforms."""
    url = None
    step = None
    tail = False
    for statement in body[payload_at:transforms_at]:
        if url is None:
            url = _key_url_in(statement)
        condition = _key_condition(statement)
        if condition:
            step = _remote_key_step(condition[1], condition[0])
            tail = _remote_key_tail(condition[1], condition[0])
            break
    if url is not None and step is None:
        raise RecoveryError('Remote key URL without a recognised key check')
    if url is None and step is not None:
        raise RecoveryError('Remote key check without a fetch URL')
    return url or '', step or 0, tail


def extract(text):
    literals = {}
    normalized = normalize_luau(text, literals=literals)
    tree = parse(normalized)
    if literals:
        for node in walk(tree):
            if isinstance(node, n.String) and node.raw in literals:
                value = literals[node.raw]
                if isinstance(value, bytes):
                    # A payload buffer: keep the placeholder spelling, expose the bytes.
                    node.s = value
                    node.buffer = True
                else:
                    node.raw = value
                    node.s = node.raw.encode('ascii')
    try:
        outer = tree.body.body[0].values[0]
        loader = outer.func
        if isinstance(outer, n.Invoke):
            factory = next(f.value for f in outer.source.fields if name(f.key) == name(outer.func))
            loader = factory.body.body[-1].values[0]
        main = next(x.values[0] for x in walk(loader.body)
                    if isinstance(x, n.Assign) and x.values and isinstance(x.values[0], n.AnonymousFunction)
                    and any(_is_payload_table(y) for y in x.values[0].body.body))
        body = main.body.body
        payload_at = next(i for i, x in enumerate(body) if _is_payload_table(x))
        fields = body[payload_at].values[0].fields
        buffers = [getattr(f.value, 'buffer', False) for f in fields]
        if any(buffers) and not all(buffers):
            raise RecoveryError('Mixed buffer and string payload copies')
        if all(buffers):
            # Raw bytes read with buffer.tostring; there is no base-85 stage.
            if 'buffer.tostring' not in source(main):
                raise RecoveryError('Payload buffers without a buffer.tostring reader')
            payloads = [f.value.s for f in fields]
        else:
            payloads = [f.value.raw if f.value.raw.isascii() and '\\' not in f.value.raw
                        else f.value.s.decode('ascii') for f in fields]
        metadata = [table_numbers(x.values[0]) for x in body[payload_at + 1:payload_at + 6]]
        # Newer builds pad the seed table; the loader only indexes one entry per payload.
        metadata[0] = metadata[0][:len(payloads)]
        if any(len(row) != len(payloads) for row in metadata):
            raise RecoveryError("Payload metadata length mismatch")
        # Later builds put a byte string between the metadata and the alphabet. The
        # integrity loop that reads it is matched below.
        strings = []
        for x in body[payload_at + 6:payload_at + 8]:
            if not (isinstance(x, n.LocalAssign) and len(x.values) == 1 and isinstance(x.values[0], n.String)):
                break
            strings.append((name(x.targets[0]), _string_bytes(x.values[0])))
        alphabets = [value for _, value in strings if len(value) == 85 and len(set(value)) == 85]
        if len(alphabets) != 1:
            raise RecoveryError('Transport alphabet must contain 85 distinct characters')
        alphabet = alphabets[0].decode('latin-1')
        extra_strings = {key: value for key, value in strings if value is not alphabets[0]}
        transform_nodes = [i for i, x in enumerate(body)
                           if isinstance(x, n.Assign) and x.values and isinstance(x.values[0], n.Call)
                           and isinstance(x.values[0].func, n.AnonymousFunction)]
        transforms_at = transform_nodes[0] if transform_nodes else len(body)
        key_url, key_step, key_tail = _remote_key(body, payload_at, transforms_at)
        transforms = [extract_pre(x.values[0].func) for x in body
                      if isinstance(x, n.Assign) and x.values and isinstance(x.values[0], n.Call)
                      and isinstance(x.values[0].func, n.AnonymousFunction)]
        if len(transforms) != 2:
            raise RecoveryError('Expected two pre-permutation transforms')
        env_at = next(i for i, x in enumerate(body) if isinstance(x, n.Do) and any(
            isinstance(y, n.LocalFunction) and len(y.args) == 1 for y in walk(x))
            and 'rawequal' in source(x))
        integrity_seed = integer(body[env_at - 1].values[0])
        env_fn = next(x for x in body[env_at].body.body if isinstance(x, n.LocalFunction))
        integrity_mul = integer(env_fn.body.body[0].values[0].left.left.right)
        stream_at = next(i for i in range(env_at, len(body)) if isinstance(body[i], n.Fornum))
        integrity_bytes = b''
        integrity_byte_multiplier = integrity_mul
        if extra_strings:
            # for i=1,#S do A=(A*M+S:byte(i))%2^32 end  -- mixes S into the integrity value.
            loop = body[stream_at]
            mixed = _integrity_string_loop(loop, extra_strings)
            if mixed is None:
                raise RecoveryError('Unrecognised use of the loader byte string')
            integrity_bytes, integrity_byte_multiplier = mixed
            stream_at = next(i for i in range(stream_at + 1, len(body)) if isinstance(body[i], n.Fornum))
        stream = body[stream_at]
        state = name(stream.body.body[0].targets[0])
        stream_mul, stream_inc = affine(stream.body.body[0].values[0], state)
        args = outer.args
        if isinstance(outer, n.Invoke):
            # luaparser drops the second argument list of :factory()(...).
            tail = re.search(r":\s*" + re.escape(name(outer.func)) +
                             r"\s*\(\s*\)\s*(\([^()]*\))\s*;?\s*\Z", normalized)
            if not tail:
                raise RecoveryError("Missing loader arguments")
            args = parse("return loader" + tail[1]).body.body[0].values[0].args
        numeric_arg = integer(args[3])
        after = []
        for x in body[stream_at + 1:]:
            if isinstance(x, n.Fornum) and any(isinstance(y, n.Call) and source(y.func) == 'string.char' for y in walk(x)):
                update = x.body.body[0]
                variable = name(update.targets[0])
                pos = body.index(x)
                constants = transform_locals(body, pos, variable)
                seed = constants.pop(variable)
                mul, inc = affine(update.values[0], variable, constants)
                output = next(y for y in walk(x) if isinstance(y, n.Call) and source(y.func) == 'string.char')
                expression = output.args[0]
                if type(expression).__name__ != 'ModOp' or type(expression.left).__name__ != 'SubOp':
                    raise RecoveryError('Unsupported post-transform byte expression')
                position_expr = expression.left.right
                after.append(PostTransform(seed, mul, inc, floor_divisor(x, variable, constants),
                                            position_expr, name(x.target)))
                if len(after) == 4:
                    after_end = pos
                    break
        signature_node = next(x for x in body[after_end:] if isinstance(x, n.LocalAssign) and x.values
                              and type(x.values[0]).__name__ == 'EqToOp' and isinstance(x.values[0].right, n.String))
        signature = signature_node.values[0].right.s
        roll_at = after_end + 2
        roll_seed = integer(body[roll_at].values[0])
        roll_expected = integer(body[roll_at + 2].values[0].right)
        interpreter = next(x.values[0] for x in reversed(body) if isinstance(x, n.Assign)
                           and x.values and isinstance(x.values[0], n.AnonymousFunction))
        dispatch = next(x for x in walk(interpreter) if isinstance(x, n.LocalFunction)
                        and len(x.args) == 2 and x.body.body and isinstance(x.body.body[0], n.LocalAssign)
                        and type(x.body.body[0].values[0]).__name__ == 'ModOp')
        transform = dispatch.body.body[0].values[0]
        add = integer(transform.left.right)
        modulus = integer(transform.right)
        selector = name(dispatch.body.body[0].targets[0])
        handlers = {}
        for x in walk(dispatch):
            if isinstance(x, (n.If, n.ElseIf)) and type(x.test).__name__ == 'EqToOp':
                value = _selector_equality(x.test, selector)
                if value is not None:
                    if value in handlers:
                        raise RecoveryError(f'Duplicate handler selector {value}')
                    handlers[value] = _unwrap_do(x.body)
        # Identify the key-dependent string cipher by its fixed rolling multiplier.
        constant_fn = next(x for x in body if isinstance(x, n.LocalFunction) and len(x.args) == 3
                           and uses_fixed_multiplier(x, 65599))
        constant_key = integer(body[body.index(constant_fn) - 1].values[0])
        # Locate the opcode formula by its PC-square term, not randomized field names.
        formula = next(x.values[0] for x in walk(interpreter) if isinstance(x, n.LocalAssign) and x.values
                       and type(x.values[0]).__name__ == 'ModOp' and source(x.values[0]).count('% 11') == 2)
        # Header and PC factor are literals adjacent to the signature-byte calls.
        header = next(integer(x.left) for x in walk(formula) if type(x).__name__ == 'AddOp'
                      and isinstance(x.left, n.Number) and isinstance(x.right, n.Call))
        pc_mul = next(integer(x.right) for x in walk(formula) if type(x).__name__ == 'MultOp'
                      and isinstance(x.left, n.Name) and isinstance(x.right, n.Number))
        wrapper = Wrapper(hashlib.sha256(text.encode()).hexdigest(), payloads, alphabet, *metadata,
                        transforms, integrity_seed, integrity_mul,
                       stream_mul, stream_inc, numeric_arg % 256 + 1,
                       after, signature, roll_seed, roll_expected, constant_key, add, modulus,
                        header, pc_mul, dispatch, handlers, interpreter, body,
                          genuine_variant(normalized, len(payloads)),
                          integrity_bytes, integrity_byte_multiplier,
                          key_url, key_step, key_tail)
        return wrapper
    except (AttributeError, IndexError, StopIteration, TypeError) as exc:
        raise RecoveryError(f'Unsupported wrapper structure: {exc}') from exc
