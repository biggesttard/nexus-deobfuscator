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
            local v10 = getgenv()
            if type(v10) == "table" then
                v10.obfuscatenow = "PROTECT AT [HTTPS://obfuscating.lol](HTTPS://obfuscating.lol) !!!!"
            end
        end
    end)
    local v11 = arg or 0
    while true do
        v11 = (v11 * 1103515245 + 12345) % 2147483648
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
    local v12, v13 = pcall(function()
        return game:GetService("Workspace")
    end)
    v7(v12 and v13 == workspace, 8)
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
    local v14 = {}
    for i, v15 in ipairs(arg4) do
        v14[i] = v15
    end
    for i2 = #v14, 2, -1 do
        local v16 = random(i2)
        v14[i2], v14[v16] = v14[v16], v14[i2]
    end
    return v14
end
function v5.Vo()
    if typeof(game) ~= "Instance" then
        return
    end
    local v17 = v9(v8)
    local v24 = 0
    for i3 = 1, min(7, #v17) do
        local v18 = v17[i3]
        local v19 = v18[1]
        local v21 = v18[2]
        local v26 = v18[3]
        local v22 = v18[4]
        local v23, v25 = pcall(function()
            local v20 = game:GetService(v19)
            return v20[v21](v20, v22)
        end)
        if not v23 then
            if not game:FindService(v19) then
                v6(3)
            end
        else
            v24 = v24 + 1
            v7(typeof(v25) == v26, 1)
            if type(v25) == "table" and v and v(v25) then
                v6(2)
            end
        end
    end
    v7(v24 >= 1, 4)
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
        local v27, v28 = pcall(function()
            return Path2DControlPoint.new(UDim2.new(), UDim2.new(), UDim2.new())
        end)
        if v27 then
            v7(typeof(v28) == "Path2DControlPoint", 9)
        end
    end
    if UDim2 ~= nil then
        local v29, v30 = pcall(function()
            return UDim2.new(0, 0, 0, 0)
        end)
        if v29 then
            v7(typeof(v30) == "UDim2", 9)
        end
    end
    if Vector3 ~= nil then
        local v31, v32 = pcall(function()
            return Vector3.new(0, 0, 0)
        end)
        if v31 then
            v7(typeof(v32) == "Vector3", 9)
        end
    end
    if CFrame ~= nil then
        local v33, v34 = pcall(function()
            return CFrame.new()
        end)
        if v33 then
            v7(typeof(v34) == "CFrame", 9)
        end
    end
    if Color3 ~= nil then
        local v35, v36 = pcall(function()
            return Color3.new(0, 0, 0)
        end)
        if v35 then
            v7(typeof(v36) == "Color3", 9)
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
print("yo yo yo")
for i4 = 1, 10 do
    warn("wassup")
end
