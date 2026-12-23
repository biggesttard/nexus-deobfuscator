-- Decompiled with NexusServices Deobfuscator

local type, typeof, pcall, error, rawget, getmetatable, ipairs, rawequal =
    type, typeof, pcall, error, rawget, getmetatable, ipairs, rawequal
local random = math.random
local min = math.min
local isfrozen = type(table) == "table" and table.isfrozen or nil
local spawn = type(task) == "table" and task.spawn or nil
local wait2 = type(task) == "table" and task.wait or wait
local LOT_DEV = rawget(_G, "LOT_DEV") or false
local methods = {}

local function handleFailure(failureCode)
    if LOT_DEV then
        print(failureCode)
        return
    end

    pcall(function()
        if type(getgenv) == "function" then
            local environment = getgenv()
            if type(environment) == "table" then
                print("seems like your using an unauthorized runtime. please stop trying to reverse engineer u fuckass")
                environment.obfuscatenow = "PROTECT AT [HTTPS://obfuscating.lol](HTTPS://obfuscating.lol) !!!!"
            end
        end
    end)

    local state = failureCode or 0
    while true do
        state = (state * 1103515245 + 12345) % 2147483648
    end
end

local function checkCondition(condition, code)
    if not condition then
        handleFailure(code)
    end
end

function methods.ZV()
    if typeof(game) ~= "Instance" then
        return
    end
    checkCondition(game.ClassName == "DataModel", 7)
    checkCondition(game.Parent == nil, 7)

    local success, Workspace = pcall(function()
        return game:GetService("Workspace")
    end)

    checkCondition(success and Workspace == workspace, 8)
end

local rows = {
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
    {"CollectionService", "GetAllTags", "table", nil},
    {"PathfindingService", "CreatePath", "Instance", nil},
    {"PhysicsService", "GetCollisionGroups", "table", nil},
    {"LogService", "GetLogHistory", "table", nil}
}

local function shuffleCopy(items)
    local shuffled = {}
    for index, item in ipairs(items) do
        shuffled[index] = item
    end
    for i = #shuffled, 2, -1 do
        local position = i
        local randomIndex = random(position)
        shuffled[position], shuffled[randomIndex] = shuffled[randomIndex], shuffled[position]
    end
    return shuffled
end

function methods.Vo()
    if typeof(game) ~= "Instance" then
        return
    end
    local shuffledItems = shuffleCopy(rows)
    local count = 0
    for i2 = 1, min(7, #shuffledItems) do
        local position2 = i2
        local item2 = shuffledItems[position2]
        local serviceName = item2[1]
        local methodName = item2[2]
        local expectedType = item2[3]
        local argument = item2[4]

        local success2, result = pcall(function()
            local service = game:GetService(serviceName)
            return service[methodName](service, argument)
        end)

        if not success2 then
            if not game:FindService(serviceName) then
                handleFailure(3)
            end
        else
            count = count + 1
            checkCondition(typeof(result) == expectedType, 1)
            if type(result) == "table" and isfrozen and isfrozen(result) then
                handleFailure(2)
            end
        end
    end
    checkCondition(count >= 1, 4)
end

function methods.eb()
    checkCondition(rawequal(type, type), 6)
    checkCondition(rawequal(pcall, pcall), 6)
    checkCondition(rawequal(error, error), 6)
    checkCondition(rawequal(getmetatable, getmetatable), 6)
    checkCondition(rawequal(rawget, rawget), 6)
    checkCondition(rawequal(rawequal, rawequal), 6)
    checkCondition(rawequal(ipairs, ipairs), 6)
    checkCondition(rawequal(typeof, typeof), 6)
    checkCondition(rawequal(math.random, random), 6)
end

function methods.Isn()
    if typeof(game) ~= "Instance" then
        return
    end
    if Path2DControlPoint ~= nil then
        local success3, path2DControlPoint = pcall(function()
            return Path2DControlPoint.new(UDim2.new(), UDim2.new(), UDim2.new())
        end)

        if success3 then
            checkCondition(typeof(path2DControlPoint) == "Path2DControlPoint", 9)
        end
    end
    if UDim2 ~= nil then
        local success4, uDim2 = pcall(function()
            return UDim2.new(0, 0, 0, 0)
        end)

        if success4 then
            checkCondition(typeof(uDim2) == "UDim2", 9)
        end
    end
    if Vector3 ~= nil then
        local success5, vector3 = pcall(function()
            return Vector3.new(0, 0, 0)
        end)

        if success5 then
            checkCondition(typeof(vector3) == "Vector3", 9)
        end
    end
    if CFrame ~= nil then
        local success6, cFrame = pcall(function()
            return CFrame.new()
        end)

        if success6 then
            checkCondition(typeof(cFrame) == "CFrame", 9)
        end
    end
    if Color3 ~= nil then
        local success7, color3 = pcall(function()
            return Color3.new(0, 0, 0)
        end)

        if success7 then
            checkCondition(typeof(color3) == "Color3", 9)
        end
    end

    local rows2 = {
        {
            OverlapParams,
            function()
                return OverlapParams.new()
            end,
            "OverlapParams"
        },
        {
            RaycastParams,
            function()
                return RaycastParams.new()
            end,
            "RaycastParams"
        },
        {
            CatalogSearchParams,
            function()
                return CatalogSearchParams.new()
            end,
            "CatalogSearchParams"
        },
        {
            DateTime,
            function()
                return DateTime.now()
            end,
            "DateTime"
        },
        {
            PhysicalProperties,
            function()
                return PhysicalProperties.new(0.7)
            end,
            "PhysicalProperties"
        },
        {
            Font,
            function()
                return Font.new("rbxasset://fonts/families/SourceSansPro.json")
            end,
            "Font"
        },
        {
            FloatCurveKey,
            function()
                return FloatCurveKey.new(0, 0, Enum.KeyInterpolationMode.Constant)
            end,
            "FloatCurveKey"
        },
        {
            Region3int16,
            function()
                return Region3int16.new(Vector3int16.new(0, 0, 0), Vector3int16.new(0, 0, 0))
            end,
            "Region3int16"
        }
    }

    for index2, item3 in ipairs(rows2) do
        if item3[1] ~= nil then
            local success8, result2 = pcall(item3[2])
            if success8 then
                checkCondition(typeof(result2) == item3[3], 9)
            end
        end
    end
end

function methods.TL()
    methods.ZV()
    methods.Vo()
    methods.eb()
    methods.Isn()
    if type(spawn) == "function" and type(wait2) == "function" then
        spawn(function()
            while true do
                pcall(wait2, 20 + random(25))
                methods.ZV()
                methods.Vo()
                methods.eb()
                methods.Isn()
            end
        end)
    end
    return methods
end

methods.TL()
if not debug or type(debug.info) ~= "function" then
    error("This environment is not supported. Verify that the debug library is fully accessible.", 0)
end

local function formatMessage(text)
    return "Hello, " .. text
end

print(formatMessage("NexusServices"))
