"""Compare direct operators and table-dispatched VM handlers without running Lua."""

import pytest

from nexus_deobfuscator.handlers import (
    HandlerHelpers, _operator_tables, _stack_role, analyze_handler,
)
from nexus_deobfuscator.syntax import parse, source


@pytest.mark.parametrize('definition, role', [
    ('function(x) top=top+1 stack[top]=x end', 'push'),
    ('function(x,i) i=top+1 top=i stack[i]=x end', 'push'),
    ('function() local x=stack[top] top=top-1 return x end', 'pop'),
    ('function(tmp) tmp=stack[top] stack[top]=nil top=top-1 return tmp end', 'pop'),
    ('function() return stack[top-1] end', 'peek'),
])
def test_stack_roles(definition, role):
    assert _stack_role(parse('return ' + definition).body.body[0].values[0]) == role


def helpers(definitions):
    return HandlerHelpers('push', 'pop', 'peek', 'arg', 'pc', 'pool', 'scope', 'args',
                          _operator_tables(parse(definitions).body.body))


@pytest.mark.parametrize('expr, operation', [
    ('a-b', 'SUB'), ('a/b', 'DIV'), ('math.floor(a/b)', 'FLOOR_DIV'),
    ('a..b', 'CONCAT'), ('a>=b', 'GE'), ('a~=b', 'NE'),
])
@pytest.mark.parametrize('right, suffix, mode', [
    ('pop()', '', 'stack'), ('pool[arg]', '_CONST', 'stack-constant-right'),
])
def test_indirect_binary_matches_direct(expr, operation, right, suffix, mode):
    h = helpers(f'local ops={{}} ops[179]=function(a,b) return {expr} end')
    prefix = f'local b={right} local a=pop() '
    direct = parse(prefix + f'push({expr})').body
    indirect = parse(prefix + 'push(ops[179](a,b))').body
    original = source(indirect)
    result = analyze_handler(indirect, h)
    assert result == analyze_handler(direct, h)
    assert (result.operation, result.operand_mode) == (operation + suffix, mode)
    assert source(indirect) == original


@pytest.mark.parametrize('expr, operation', [('-x', 'NEGATE'), ('not x', 'NOT'), ('#x', 'LENGTH')])
def test_unary_table_uses_its_own_slot(expr, operation):
    h = helpers(f'ops[7]=function(x,y) return x-y end unary[7]=function(x) return {expr} end')
    result = analyze_handler(parse('push(unary[7](pop()))').body, h)
    assert (result.operation, result.stack_pop, result.stack_push) == (operation, 1, 1)


@pytest.mark.parametrize('expr', ['b-a', 'a+b*2', 'other(a,b)', 'a-b'])
def test_unknown_or_wrong_arity_is_not_tuple_unwrap(expr):
    h = helpers(f'ops[4]=function(a,b) return {expr} end')
    args = 'pop()' if expr == 'a-b' else 'pop(),pop()'
    assert analyze_handler(parse(f'push(ops[4]({args}))').body, h).operation == 'UNCLASSIFIED'
