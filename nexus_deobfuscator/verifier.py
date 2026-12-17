"""Differential verifier: the ``verify`` command.

Differential validation of structured output against the low-level translation.

Both programs run in a fresh Lua 5.4 state (via ``lupa``) against the same
recording mock of a Roblox-like environment. Every global read, index,
assignment, and call on mock objects is logged; callbacks passed to mock
methods are invoked once so their bodies are exercised. An instruction budget
stops non-terminating code: logs are compared up to the point where the
reference program ran out of budget.

This is evidence, not proof: only paths reachable under the mock are compared.
No part of the obfuscated wrapper is executed.
"""

from dataclasses import dataclass

from .errors import RecoveryError

_HARNESS = r'''
return function(source, budget, seed, dev_flag, packed)
    local log = {}
    local names = setmetatable({}, {__mode = "k"})
    local shadows = setmetatable({}, {__mode = "k"})
    local children = setmetatable({}, {__mode = "k"})
    local exhausted = false
    local depth = 0
    local proxy_mt = {}
    local describe

    local function normalize(message)
        if type(message) ~= "string" then return describe(message) end
        message = message:gsub("^.-:%d+: ", "")
        if message:find("attempt to", 1, true) or message:find("bad argument", 1, true) then
            return "runtime-error"
        end
        return message
    end

    local function record(...)
        if exhausted then return end
        local parts = table.pack(...)
        for index = 1, parts.n do parts[index] = describe(parts[index]) end
        log[#log + 1] = table.concat(parts, " ", 1, parts.n)
    end

    local function proxy(name)
        local object = setmetatable({}, proxy_mt)
        names[object] = name
        shadows[object] = {}
        children[object] = {}
        return object
    end

    function describe(value)
        local kind = type(value)
        if kind == "string" then return string.format("%q", value) end
        if kind == "table" then
            if names[value] then return "<" .. names[value] .. ">" end
            local count = 0
            for _ in next, value do count = count + 1 end
            return "table#" .. count
        end
        if kind == "number" then
            if value ~= value then return "nan" end
            if math.type(value) == "integer" then return tostring(value) end
            return string.format("%.17g", value)
        end
        return kind == "function" and "function" or tostring(value)
    end

    proxy_mt.__index = function(self, key)
        record("index", self, key)
        local stored = shadows[self][key]
        if stored ~= nil then return stored end
        local cached = children[self][key]
        if cached == nil then
            cached = proxy(names[self] .. "." .. tostring(key))
            children[self][key] = cached
        end
        return cached
    end
    proxy_mt.__newindex = function(self, key, value)
        record("set", self, key, value)
        shadows[self][key] = value
    end
    proxy_mt.__call = function(self, ...)
        local arguments = table.pack(...)
        record("call", self, table.unpack(arguments, 1, arguments.n))
        if depth < 3 then
            for index = 1, arguments.n do
                if type(arguments[index]) == "function" then
                    depth = depth + 1
                    local ok, message = pcall(arguments[index], proxy("arg"), proxy("arg"))
                    depth = depth - 1
                    record("callback", ok, ok and "" or normalize(message))
                end
            end
        end
        return proxy(names[self] .. "()")
    end
    proxy_mt.__tostring = function(self) return names[self] end
    proxy_mt.__len = function(self) record("len", self) return 0 end
    proxy_mt.__concat = function(left, right)
        record("concat", left, right)
        return describe(left) .. describe(right)
    end
    proxy_mt.__eq = function(left, right) return rawequal(left, right) end
    proxy_mt.__lt = function(left, right) record("lt", left, right) return false end
    proxy_mt.__le = function(left, right) record("le", left, right) return false end
    for _, event in ipairs({"__add", "__sub", "__mul", "__div", "__mod", "__pow", "__unm", "__idiv"}) do
        proxy_mt[event] = function(left, right)
            record(event, left, right)
            return proxy("arith")
        end
    end

    local environment = {}
    local quiet = {getfenv = true, unpack = true, setfenv = true}
    setmetatable(environment, {__index = function(_, key)
        if quiet[key] then return nil end
        record("global", key)
        local value = proxy(tostring(key))
        rawset(environment, key, value)
        return value
    end})
    for _, name in ipairs({"type", "pcall", "error", "rawget", "rawset", "rawequal", "rawlen",
                           "getmetatable", "setmetatable", "ipairs", "pairs", "next", "select",
                           "tostring", "tonumber", "assert", "xpcall"}) do
        environment[name] = _G[name]
    end
    environment.table, environment.string, environment.math = table, string, math
    environment.coroutine, environment.utf8 = coroutine, utf8
    environment._G = environment
    environment.print = function(...) record("print", ...) end
    environment.warn = function(...) record("warn", ...) end
    environment.typeof = function(value)
        if type(value) == "table" and names[value] then return "Instance" end
        return type(value)
    end
    if dev_flag then environment.LOT_DEV = true end

    local chunk, message = load(source, "=program", "t", environment)
    if not chunk then return nil, message end
    math.randomseed(seed)
    local count = 0
    local thread = coroutine.create(chunk)
    debug.sethook(thread, function()
        count = count + 1
        if count >= budget then
            if not exhausted then
                log[#log + 1] = "BUDGET"
                exhausted = true
                debug.sethook(thread, function() error("budget", 0) end, "", 1)
            end
            error("budget", 0)
        end
    end, "", 1000)
    local results = table.pack(coroutine.resume(thread))
    local ok, result = results[1], results[2]
    if ok and coroutine.status(thread) ~= "dead" then
        ok, result = false, "program yielded"
    end
    if not exhausted then
        if ok then
            -- The literal translator returns a single pack, including trailing nils.
            local values, first = results, 2
            if packed then values, first = result, 1 end
            local parts = {"END true"}
            for i = first, values.n do
                parts[#parts + 1] = describe(values[i])
            end
            log[#log + 1] = table.concat(parts, " ")
        else
            log[#log + 1] = "END false " .. normalize(result)
        end
    end
    -- Keep event boundaries even if a string contains a newline and "BUDGET".
    return log
end
'''


@dataclass
class DifferentialReport:
    reference_events: int
    candidate_events: int
    compared_events: int
    reference_exhausted: bool
    candidate_exhausted: bool
    mismatch: str | None

    @property
    def ok(self):
        return self.mismatch is None


def _runtime():
    try:
        import lupa.lua54 as lua
    except ImportError:  # pragma: no cover - depends on the lupa build
        try:
            import lupa as lua
        except ImportError as exc:
            raise RecoveryError('differential validation requires the "lupa" package') from exc
    return lua.LuaRuntime(unpack_returned_tuples=True, encoding=None)


def run_logged(source, *, budget=2_000_000, seed=1, dev_flag=True, packed=False):
    if budget < 1000:
        raise RecoveryError('Lua instruction budget must be at least 1000')
    runtime = _runtime()
    harness = runtime.execute(_HARNESS)
    result = harness(source.encode('utf-8'), budget // 1000, seed, dev_flag, packed)
    if isinstance(result, tuple):
        _, error = result
        error = error.decode('utf-8', 'backslashreplace')
        raise RecoveryError(f'Lua could not load the program: {error}')
    return [result[i].decode('utf-8', 'surrogateescape') for i in range(1, len(result) + 1)]


def compare_logs(reference, candidate):
    ref_exhausted = 'BUDGET' in reference
    cand_exhausted = 'BUDGET' in candidate
    ref = reference[:reference.index('BUDGET')] if ref_exhausted else reference
    cand = candidate[:candidate.index('BUDGET')] if cand_exhausted else candidate
    limit = min(len(ref), len(cand))
    mismatch = None
    for index in range(limit):
        if ref[index] != cand[index]:
            mismatch = f'event {index}: reference {ref[index]!r} != structured {cand[index]!r}'
            break
    if mismatch is None:
        if ref_exhausted and not limit:
            mismatch = 'instruction budget exhausted before any events could be compared'
        elif not ref_exhausted and not cand_exhausted and len(ref) != len(cand):
            mismatch = f'event counts differ: reference {len(ref)} vs structured {len(cand)}'
        elif not ref_exhausted and cand_exhausted:
            mismatch = 'structured program exhausted its budget before the reference finished'
        elif ref_exhausted and not cand_exhausted and len(cand) < len(ref):
            mismatch = 'structured program finished before reproducing the reference events'
    return DifferentialReport(len(ref), len(cand), limit, ref_exhausted, cand_exhausted, mismatch)


def differential_check(reference_source, candidate_source, *, budget=2_000_000, seeds=(1, 2),
                       dev_flags=(True, False), packed_reference=False):
    reports = []
    for seed in seeds:
        for dev_flag in dev_flags:
            reference = run_logged(reference_source, budget=budget, seed=seed, dev_flag=dev_flag,
                                   packed=packed_reference)
            candidate = run_logged(candidate_source, budget=budget, seed=seed, dev_flag=dev_flag)
            reports.append(((seed, dev_flag), compare_logs(reference, candidate)))
    return reports
