"""Lua syntax helpers, used by ``wrapper`` and ``handlers``.

Thin helpers over ``luaparser``: parsing, tree walking, name lookup, source
rendering, and a small, explicit evaluator for the integer expressions found
in wrapper constants (arithmetic, comparisons, ``math.floor``). Only that
whitelisted numeric language is evaluated. No Lua from the input is ever run.
"""

import math
import re
import operator
from luaparser import ast
from luaparser import astnodes as n
from .errors import RecoveryError


def walk(node):
    if isinstance(node, n.Node):
        yield node
        for key, value in vars(node).items():
            if key.startswith('_') or key == 'comments':
                continue
            if isinstance(value, n.Node):
                yield from walk(value)
            elif isinstance(value, list):
                for child in value:
                    yield from walk(child)


def source(node):
    return ast.to_lua_source(node)


def name(node):
    return node.id if isinstance(node, n.Name) else None


def assignments(block):
    return [x for x in block.body if isinstance(x, (n.Assign, n.LocalAssign))]


def has_name(node, identifier):
    return any(isinstance(x, n.Name) and x.id == identifier for x in walk(node))


OPS = {
    'AddOp': operator.add, 'SubOp': operator.sub, 'MultOp': operator.mul,
    'FloatDivOp': operator.truediv, 'FloorDivOp': operator.floordiv,
    'ModOp': operator.mod, 'ExpoOp': operator.pow,
    'EqToOp': operator.eq, 'NotEqToOp': operator.ne,
    'LessThanOp': operator.lt, 'LessOrEqThanOp': operator.le,
    'GreaterThanOp': operator.gt, 'GreaterOrEqThanOp': operator.ge,
}


def number(node, env=None, *, numeric_mode='lua'):
    """Fold arithmetic, not calls to input-defined Lua functions or host code."""
    env = env or {}
    if isinstance(node, n.Number):
        return node.n
    if isinstance(node, n.Name) and node.id in env:
        return env[node.id]
    if isinstance(node, n.Invoke) and name(node.func) == 'byte' and len(node.args) == 1:
        data = env.get(('bytes', name(node.source)))
        if isinstance(data, bytes):
            index = integer(node.args[0], env, numeric_mode=numeric_mode)
            if not 1 <= index <= len(data):
                raise RecoveryError('Packed constant byte index out of bounds')
            return data[index - 1]
    kind = type(node).__name__
    if kind in OPS:
        left = number(node.left, env, numeric_mode=numeric_mode)
        right = number(node.right, env, numeric_mode=numeric_mode)
        if numeric_mode == 'signed32-generator':
            if kind == 'MultOp':
                return (left * right + 2**31) % 2**32 - 2**31
            if kind == 'ModOp':
                # The producer's integer remainder truncates toward zero.
                return (abs(left) % abs(right)) * (-1 if left < 0 else 1)
        return OPS[kind](left, right)
    if kind == 'UMinusOp':
        return -number(node.operand, env, numeric_mode=numeric_mode)
    if isinstance(node, n.Call) and source(node.func) == 'math.floor' and len(node.args) == 1:
        return math.floor(number(node.args[0], env, numeric_mode=numeric_mode))
    if isinstance(node, n.Index):
        return number(node.value, env, numeric_mode=numeric_mode)[
            number(node.idx, env, numeric_mode=numeric_mode)]
    raise RecoveryError(f'Unsupported numeric expression: {source(node)[:140]}')


def integer(node, env=None, *, numeric_mode='lua'):
    value = number(node, env, numeric_mode=numeric_mode)
    if not isinstance(value, (int, float)) or int(value) != value:
        raise RecoveryError('Expected an integer constant')
    return int(value)


def table_numbers(node):
    if not isinstance(node, n.Table):
        raise RecoveryError('Expected a numeric metadata table')
    return [integer(x.value) for x in node.fields]


def parse(text):
    try:
        return ast.parse(text)
    except Exception as exc:
        raise RecoveryError(f'Lua parse failed: {str(exc)[:500]}') from exc


# Match literals and comments first so encoded data stays byte-identical.
_LUA_TOKENS = re.compile(
    r"""(?:--)?\[(=*)\[.*?\]\1\]|--[^\r\n]*|"(?:\\.|[^"\\]++)*"|'(?:\\.|[^'\\]++)*'"""
    r'|(?P<typed>local\s+\w+)\s*:\s*(?:number|boolean)(?=\s*=)'
    r'|local\s+type\b|(?P<alias>type\s+[a-zA-Z_]\w*\s*=\s*(?:number|boolean|string)\b)'
    r'(?=\s*(?:[a-zA-Z_;]|\Z))'
    r'|[a-zA-Z_]\w*|(?P<number>0[xX][\da-fA-F_]+|0[bB][01_]+|\d[\d_]*)',
    re.S,
)


def normalize_luau(text, *, literals=None):
    """Normalize Luau integers, typed locals and primitive type aliases outside literals."""
    # Keep large, unescaped ASCII strings out of ANTLR's per-character token
    # buffers. The caller restores them by raw spelling, never decoded value.
    prefix = '__nexus_literal_'
    if literals is not None:
        while prefix in text:
            prefix += '_'

    def replace(match):
        if (literals is not None and match.end() - match.start() > 1002
                and text[match.start()] in ('"', "'")):
            raw = text[match.start() + 1:match.end() - 1]
            if raw.isascii() and '\\' not in raw and '\n' not in raw and '\r' not in raw:
                key = prefix + str(len(literals))
                literals[key] = raw
                return '"' + key + '"'

        if match['alias']:
            # Type aliases have no runtime effect. Preserve offsets for parse errors.
            return re.sub(r'\S', ' ', match[0])
        if match['typed']:
            return match['typed']
        if not match['number']:
            return match[0]
        token = match[0].replace('_', '')
        if token.lower().startswith(('0x', '0b')):
            return str(int(token, 0))
        return token

    try:
        return _LUA_TOKENS.sub(replace, text)
    except ValueError as exc:
        raise RecoveryError('Invalid Luau integer literal') from exc
