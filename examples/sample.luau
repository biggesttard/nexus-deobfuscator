-- oh my days deobfuscated this obfuscator with this special deobfuscator so insane
local type, typeof, pcall, error, rawget, getmetatable, ipairs, rawequal = type, typeof, pcall, error, rawget, getmetatable, ipairs, rawequal
local random = math.random
local min = math.min
local v = type(table) == "table" and table.isfrozen or nil
local v2 = type(task) == "table" and task.spawn or nil
local v3 = type(task) == "table" and task.wait or wait
local v4 = rawget(_G, "LOT_DEV") or false
local v5 = {}
local function v6(arg)
    if v4 then
        print(arg)
        return
    end
    pcall(function()
        if type(getgenv) == "function" then
            local v11 = getgenv()
            if type(v11) == "table" then
                v11.obfuscatenow = "PROTECT AT [HTTPS://obfuscating.lol](HTTPS://obfuscating.lol) !!!!"
            end
        end
    end)
    local v12 = arg or 0
    while true do
        v12 = (v12 * 1103515245 + 12345) % 2147483648
    end
end
local function v7(arg2, arg3)
    if not arg2 then
        v6(arg3)
    end
end
function v5.ZV()
    if typeof(game) ~= "Instance" then
        return
    end
    v7(game.ClassName == "DataModel", 7)
    v7(game.Parent == nil, 7)
    local v13, v14 = pcall(function()
        return game:GetService("Workspace")
    end)
    v7(v13 and v14 == workspace, 8)
end
local v8 = {
    {"ScriptContext", "GetCoverageStats", "table", nil},
    {"AnalyticsService", "GetDurationLoggerTimestamp", "number", nil},
    {"VoiceChatInternal", "IsVoiceEnabledForUserIdAsync", "boolean", 0},
    {"RunService", "IsRunning", "boolean", nil},
    {"RunService", "IsStudio", "boolean", nil},
    {"RunService", "IsClient", "boolean", nil},
    {"RunService", "IsServer", "boolean", nil},
    {"Workspace", "GetRealPhysicsFPS", "number", nil},
    {"Workspace", "GetServerTimeNow", "number", nil},
    {"Players", "GetPlayers", "table", nil},
    {"Stats", "GetTotalMemoryUsageMb", "number", nil},
    {"HttpService", "GenerateGUID", "string", true},
    {"Lighting", "GetMinutesAfterMidnight", "number", nil},
    {"GuiService", "IsTenFootInterface", "boolean", nil},
    {"CollectionService", "GetAllTags", "table", nil}
}
local function v9(arg4)
    local v15 = {}
    for i, v16 in ipairs(arg4) do
        v15[i] = v16
    end
    for i2 = #v15, 2, -1 do
        local v17 = random(i2)
        v15[i2], v15[v17] = v15[v17], v15[i2]
    end
    return v15
end
function v5.Vo()
    if typeof(game) ~= "Instance" then
        return
    end
    local v18 = v9(v8)
    local v25 = 0
    for i3 = 1, min(7, #v18) do
        local v19 = v18[i3]
        local v20 = v19[1]
        local v22 = v19[2]
        local v27 = v19[3]
        local v23 = v19[4]
        local v24, v26 = pcall(function()
            local v21 = game:GetService(v20)
            return v21[v22](v21, v23)
        end)
        if not v24 then
            if not game:FindService(v20) then
                v6(3)
            end
        else
            v25 = v25 + 1
            v7(typeof(v26) == v27, 1)
            if type(v26) == "table" and v and v(v26) then
                v6(2)
            end
        end
    end
    v7(v25 >= 1, 4)
end
function v5.eb()
    v7(rawequal(type, type), 6)
    v7(rawequal(pcall, pcall), 6)
    v7(rawequal(error, error), 6)
    v7(rawequal(getmetatable, getmetatable), 6)
    v7(rawequal(rawget, rawget), 6)
    v7(rawequal(rawequal, rawequal), 6)
    v7(rawequal(ipairs, ipairs), 6)
    v7(rawequal(typeof, typeof), 6)
    v7(rawequal(math.random, random), 6)
end
function v5.Isn()
    if typeof(game) ~= "Instance" then
        return
    end
    if Path2DControlPoint ~= nil then
        local v28, v29 = pcall(function()
            return Path2DControlPoint.new(UDim2.new(), UDim2.new(), UDim2.new())
        end)
        if v28 then
            v7(typeof(v29) == "Path2DControlPoint", 9)
        end
    end
    if UDim2 ~= nil then
        local v30, v31 = pcall(function()
            return UDim2.new(0, 0, 0, 0)
        end)
        if v30 then
            v7(typeof(v31) == "UDim2", 9)
        end
    end
    if Vector3 ~= nil then
        local v32, v33 = pcall(function()
            return Vector3.new(0, 0, 0)
        end)
        if v32 then
            v7(typeof(v33) == "Vector3", 9)
        end
    end
    if CFrame ~= nil then
        local v34, v35 = pcall(function()
            return CFrame.new()
        end)
        if v34 then
            v7(typeof(v35) == "CFrame", 9)
        end
    end
    if Color3 ~= nil then
        local v36, v37 = pcall(function()
            return Color3.new(0, 0, 0)
        end)
        if v36 then
            v7(typeof(v37) == "Color3", 9)
        end
    end
end
function v5.TL()
    v5.ZV()
    v5.Vo()
    v5.eb()
    v5.Isn()
    if type(v2) == "function" and type(v3) == "function" then
        v2(function()
            while true do
                pcall(v3, 20 + random(25))
                v5.ZV()
                v5.Vo()
                v5.eb()
                v5.Isn()
            end
        end)
    end
    return v5
end
v5.TL()
local function v10(arg5)
    return "Hello, " .. arg5
end
print(v10("NexusServices"))
