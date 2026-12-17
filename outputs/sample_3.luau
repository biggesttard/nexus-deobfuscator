-- Decompiled with NexusServices Deobfuscator

local type, typeof, pcall, error, rawget, getmetatable, ipairs, rawequal =
    type, typeof, pcall, error, rawget, getmetatable, ipairs, rawequal
local random = math.random
local min = math.min
local isfrozen = type(table) == "table" and table.isfrozen or nil
local spawn2 = type(task) == "table" and task.spawn or nil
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
    {"CollectionService", "GetAllTags", "table", nil}
}

local function shuffleCopy(items)
    local shuffled = {}
    for index, item in ipairs(items) do
        shuffled[index] = item
    end
    for i = #shuffled, 2, -1 do
        local randomIndex = random(i)
        shuffled[i], shuffled[randomIndex] = shuffled[randomIndex], shuffled[i]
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
        local item2 = shuffledItems[i2]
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
end

function methods.TL()
    methods.ZV()
    methods.Vo()
    methods.eb()
    methods.Isn()
    if type(spawn2) == "function" and type(wait2) == "function" then
        spawn2(function()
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
local mainGui = Instance.new("ScreenGui")
local frame = Instance.new("Frame")
local upButton = Instance.new("TextButton")
local downButton = Instance.new("TextButton")
local onofButton = Instance.new("TextButton")
local textLabel = Instance.new("TextLabel")
local plusButton = Instance.new("TextButton")
local speedLabel = Instance.new("TextLabel")
local mineButton = Instance.new("TextButton")
local closeButton = Instance.new("TextButton")
local minimizeButton = Instance.new("TextButton")
local minimize2Button = Instance.new("TextButton")

mainGui.Name = "main"
mainGui.Parent = game.Players.LocalPlayer:WaitForChild("PlayerGui")
mainGui.ZIndexBehavior = Enum.ZIndexBehavior.Sibling
mainGui.ResetOnSpawn = false

frame.Parent = mainGui
frame.BackgroundColor3 = Color3.fromRGB(163, 255, 137)
frame.BorderColor3 = Color3.fromRGB(103, 221, 213)
frame.Position = UDim2.new(0.100320168, 0, 0.379746825, 0)
frame.Size = UDim2.new(0, 190, 0, 57)

upButton.Name = "up"
upButton.Parent = frame
upButton.BackgroundColor3 = Color3.fromRGB(79, 255, 152)
upButton.Size = UDim2.new(0, 44, 0, 28)
upButton.Font = Enum.Font.SourceSans
upButton.Text = "UP"
upButton.TextColor3 = Color3.fromRGB(0, 0, 0)
upButton.TextSize = 14

downButton.Name = "down"
downButton.Parent = frame
downButton.BackgroundColor3 = Color3.fromRGB(215, 255, 121)
downButton.Position = UDim2.new(0, 0, 0.491228074, 0)
downButton.Size = UDim2.new(0, 44, 0, 28)
downButton.Font = Enum.Font.SourceSans
downButton.Text = "DOWN"
downButton.TextColor3 = Color3.fromRGB(0, 0, 0)
downButton.TextSize = 14

onofButton.Name = "onof"
onofButton.Parent = frame
onofButton.BackgroundColor3 = Color3.fromRGB(255, 249, 74)
onofButton.Position = UDim2.new(0.702823281, 0, 0.491228074, 0)
onofButton.Size = UDim2.new(0, 56, 0, 28)
onofButton.Font = Enum.Font.SourceSans
onofButton.Text = "fly"
onofButton.TextColor3 = Color3.fromRGB(0, 0, 0)
onofButton.TextSize = 14

textLabel.Parent = frame
textLabel.BackgroundColor3 = Color3.fromRGB(242, 60, 255)
textLabel.Position = UDim2.new(0.469327301, 0, 0, 0)
textLabel.Size = UDim2.new(0, 100, 0, 28)
textLabel.Font = Enum.Font.SourceSans
textLabel.Text = "FLY GUI V3"
textLabel.TextColor3 = Color3.fromRGB(0, 0, 0)
textLabel.TextScaled = true
textLabel.TextSize = 14
textLabel.TextWrapped = true

plusButton.Name = "plus"
plusButton.Parent = frame
plusButton.BackgroundColor3 = Color3.fromRGB(133, 145, 255)
plusButton.Position = UDim2.new(0.231578946, 0, 0, 0)
plusButton.Size = UDim2.new(0, 45, 0, 28)
plusButton.Font = Enum.Font.SourceSans
plusButton.Text = "+"
plusButton.TextColor3 = Color3.fromRGB(0, 0, 0)
plusButton.TextScaled = true
plusButton.TextSize = 14
plusButton.TextWrapped = true

speedLabel.Name = "speed"
speedLabel.Parent = frame
speedLabel.BackgroundColor3 = Color3.fromRGB(255, 85, 0)
speedLabel.Position = UDim2.new(0.468421042, 0, 0.491228074, 0)
speedLabel.Size = UDim2.new(0, 44, 0, 28)
speedLabel.Font = Enum.Font.SourceSans
speedLabel.Text = "1"
speedLabel.TextColor3 = Color3.fromRGB(0, 0, 0)
speedLabel.TextScaled = true
speedLabel.TextSize = 14
speedLabel.TextWrapped = true

mineButton.Name = "mine"
mineButton.Parent = frame
mineButton.BackgroundColor3 = Color3.fromRGB(123, 255, 247)
mineButton.Position = UDim2.new(0.231578946, 0, 0.491228074, 0)
mineButton.Size = UDim2.new(0, 45, 0, 29)
mineButton.Font = Enum.Font.SourceSans
mineButton.Text = "-"
mineButton.TextColor3 = Color3.fromRGB(0, 0, 0)
mineButton.TextScaled = true
mineButton.TextSize = 14
mineButton.TextWrapped = true

closeButton.Name = "Close"
closeButton.Parent = mainGui.Frame
closeButton.BackgroundColor3 = Color3.fromRGB(225, 25, 0)
closeButton.Font = "SourceSans"
closeButton.Size = UDim2.new(0, 45, 0, 28)
closeButton.Text = "X"
closeButton.TextSize = 30
closeButton.Position = UDim2.new(0, 0, -1, 27)

minimizeButton.Name = "minimize"
minimizeButton.Parent = mainGui.Frame
minimizeButton.BackgroundColor3 = Color3.fromRGB(192, 150, 230)
minimizeButton.Font = "SourceSans"
minimizeButton.Size = UDim2.new(0, 45, 0, 28)
minimizeButton.Text = "-"
minimizeButton.TextSize = 40
minimizeButton.Position = UDim2.new(0, 44, -1, 27)

minimize2Button.Name = "minimize2"
minimize2Button.Parent = mainGui.Frame
minimize2Button.BackgroundColor3 = Color3.fromRGB(192, 150, 230)
minimize2Button.Font = "SourceSans"
minimize2Button.Size = UDim2.new(0, 45, 0, 28)
minimize2Button.Text = "+"
minimize2Button.TextSize = 40
minimize2Button.Position = UDim2.new(0, 44, -1, 57)
minimize2Button.Visible = false

speeds = 1
local LocalPlayer = game:GetService("Players").LocalPlayer
local Character = game.Players.LocalPlayer.Character
local Humanoid = Character and Character:FindFirstChildWhichIsA("Humanoid")
nowe = false
game:GetService("StarterGui"):SetCore("SendNotification", {
    Title = "FLY GUI V3",
    Text = "BY XNEO",
    Icon = "rbxthumb://type=Asset&id=5107182114&w=150&h=150"
})
Duration = 5

frame.Active = true
frame.Draggable = true

onofButton.MouseButton1Down:connect(function()
    if nowe ~= true then
        nowe = true
        for i3 = 1, speeds do
            spawn(function()
                local Heartbeat = game:GetService("RunService").Heartbeat
                tpwalking = true
                local Character2 = game.Players.LocalPlayer.Character
                local Humanoid2 = Character2 and Character2:FindFirstChildWhichIsA("Humanoid")
                while tpwalking and Heartbeat:Wait() and Character2 and Humanoid2 and Humanoid2.Parent do
                    if Humanoid2.MoveDirection.Magnitude > 0 then
                        Character2:TranslateBy(Humanoid2.MoveDirection)
                    end
                end
            end)
        end
        game.Players.LocalPlayer.Character.Animate.Disabled = true
        local Character3 = game.Players.LocalPlayer.Character
        local Humanoid3 = Character3:FindFirstChildOfClass("Humanoid") or
            Character3:FindFirstChildOfClass("AnimationController")
        for key, value in next, Humanoid3:GetPlayingAnimationTracks() do
            value:AdjustSpeed(0)
        end
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Climbing, false)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.FallingDown, false)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Flying, false)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Freefall, false)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.GettingUp, false)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Jumping, false)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Landed, false)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Physics, false)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.PlatformStanding, false)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Ragdoll, false)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Running, false)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.RunningNoPhysics, false)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Seated, false)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.StrafingNoPhysics, false)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Swimming, false)
        LocalPlayer.Character.Humanoid:ChangeState(Enum.HumanoidStateType.Swimming)
    else
        nowe = false
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Climbing, true)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.FallingDown, true)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Flying, true)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Freefall, true)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.GettingUp, true)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Jumping, true)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Landed, true)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Physics, true)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.PlatformStanding, true)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Ragdoll, true)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Running, true)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.RunningNoPhysics, true)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Seated, true)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.StrafingNoPhysics, true)
        LocalPlayer.Character.Humanoid:SetStateEnabled(Enum.HumanoidStateType.Swimming, true)
        LocalPlayer.Character.Humanoid:ChangeState(Enum.HumanoidStateType.RunningNoPhysics)
    end
    if game:GetService("Players").LocalPlayer.Character:FindFirstChildOfClass("Humanoid").RigType ~= Enum.HumanoidRigType.R6 then
        local LocalPlayer2 = game.Players.LocalPlayer
        local UpperTorso = LocalPlayer2.Character.UpperTorso
        local v7 = true
        local v8 = true
        local directions = {f = 0, b = 0, l = 0, r = 0}
        local previousDirections = {f = 0, b = 0, l = 0, r = 0}
        local upperLimit = 50
        local speed = 0
        local bodyGyro = Instance.new("BodyGyro", UpperTorso)
        bodyGyro.P = 90000
        bodyGyro.maxTorque = Vector3.new(9000000000, 9000000000, 9000000000)
        bodyGyro.cframe = UpperTorso.CFrame
        local bodyVelocity = Instance.new("BodyVelocity", UpperTorso)
        bodyVelocity.velocity = Vector3.new(0, 0.1, 0)
        bodyVelocity.maxForce = Vector3.new(9000000000, 9000000000, 9000000000)
        if nowe == true then
            LocalPlayer2.Character.Humanoid.PlatformStand = true
        end
        while nowe == true or game:GetService("Players").LocalPlayer.Character.Humanoid.Health == 0 do
            wait()
            if not (directions.l + directions.r ~= 0 or directions.f + directions.b ~= 0) then
                if not (directions.l + directions.r ~= 0 or directions.f + directions.b ~= 0) and speed ~= 0 then
                    speed = speed - 1
                    if speed < 0 then
                        speed = 0
                    end
                end
            else
                speed = speed + 0.5 + speed / upperLimit
                if speed > upperLimit then
                    speed = upperLimit
                end
            end
            if not (directions.l + directions.r ~= 0 or directions.f + directions.b ~= 0) then
                if not (directions.l + directions.r == 0 and directions.f + directions.b == 0 and speed ~= 0) then
                    bodyVelocity.velocity = Vector3.new(0, 0, 0)
                else
                    bodyVelocity.velocity = (game.Workspace.CurrentCamera.CoordinateFrame.lookVector * (previousDirections.f + previousDirections.b) +
                        (game.Workspace.CurrentCamera.CoordinateFrame * CFrame.new(previousDirections.l + previousDirections.r, (previousDirections.f + previousDirections.b) * 0.2, 0).p -
                        game.Workspace.CurrentCamera.CoordinateFrame.p)) * speed
                end
            else
                bodyVelocity.velocity = (game.Workspace.CurrentCamera.CoordinateFrame.lookVector * (directions.f + directions.b) +
                    (game.Workspace.CurrentCamera.CoordinateFrame * CFrame.new(directions.l + directions.r, (directions.f + directions.b) * 0.2, 0).p -
                    game.Workspace.CurrentCamera.CoordinateFrame.p)) * speed
                previousDirections = {f = directions.f, b = directions.b, l = directions.l, r = directions.r}
            end
            bodyGyro.cframe = game.Workspace.CurrentCamera.CoordinateFrame * CFrame.Angles(-math.rad((directions.f + directions.b) * 50 * speed / upperLimit), 0, 0)
        end
        directions = {f = 0, b = 0, l = 0, r = 0}
        previousDirections = {f = 0, b = 0, l = 0, r = 0}
        speed = 0
        bodyGyro:Destroy()
        bodyVelocity:Destroy()
        LocalPlayer2.Character.Humanoid.PlatformStand = false
        game.Players.LocalPlayer.Character.Animate.Disabled = false
        tpwalking = false
    else
        local LocalPlayer3 = game.Players.LocalPlayer
        local Torso = LocalPlayer3.Character.Torso
        local v9 = true
        local v10 = true
        local directions2 = {f = 0, b = 0, l = 0, r = 0}
        local previousDirections2 = {f = 0, b = 0, l = 0, r = 0}
        local upperLimit2 = 50
        local speed2 = 0
        local bodyGyro2 = Instance.new("BodyGyro", Torso)
        bodyGyro2.P = 90000
        bodyGyro2.maxTorque = Vector3.new(9000000000, 9000000000, 9000000000)
        bodyGyro2.cframe = Torso.CFrame
        local bodyVelocity2 = Instance.new("BodyVelocity", Torso)
        bodyVelocity2.velocity = Vector3.new(0, 0.1, 0)
        bodyVelocity2.maxForce = Vector3.new(9000000000, 9000000000, 9000000000)
        if nowe == true then
            LocalPlayer3.Character.Humanoid.PlatformStand = true
        end
        while nowe == true or game:GetService("Players").LocalPlayer.Character.Humanoid.Health == 0 do
            game:GetService("RunService").RenderStepped:Wait()
            if not (directions2.l + directions2.r ~= 0 or directions2.f + directions2.b ~= 0) then
                if not (directions2.l + directions2.r ~= 0 or directions2.f + directions2.b ~= 0) and
                    speed2 ~= 0 then
                    speed2 = speed2 - 1
                    if speed2 < 0 then
                        speed2 = 0
                    end
                end
            else
                speed2 = speed2 + 0.5 + speed2 / upperLimit2
                if speed2 > upperLimit2 then
                    speed2 = upperLimit2
                end
            end
            if not (directions2.l + directions2.r ~= 0 or directions2.f + directions2.b ~= 0) then
                if not (directions2.l + directions2.r == 0 and directions2.f + directions2.b == 0 and speed2 ~= 0) then
                    bodyVelocity2.velocity = Vector3.new(0, 0, 0)
                else
                    bodyVelocity2.velocity = (game.Workspace.CurrentCamera.CoordinateFrame.lookVector * (previousDirections2.f + previousDirections2.b) +
                        (game.Workspace.CurrentCamera.CoordinateFrame * CFrame.new(previousDirections2.l + previousDirections2.r, (previousDirections2.f + previousDirections2.b) * 0.2, 0).p -
                        game.Workspace.CurrentCamera.CoordinateFrame.p)) * speed2
                end
            else
                bodyVelocity2.velocity = (game.Workspace.CurrentCamera.CoordinateFrame.lookVector * (directions2.f + directions2.b) +
                    (game.Workspace.CurrentCamera.CoordinateFrame * CFrame.new(directions2.l + directions2.r, (directions2.f + directions2.b) * 0.2, 0).p -
                    game.Workspace.CurrentCamera.CoordinateFrame.p)) * speed2
                previousDirections2 = {f = directions2.f, b = directions2.b, l = directions2.l, r = directions2.r}
            end
            bodyGyro2.cframe = game.Workspace.CurrentCamera.CoordinateFrame * CFrame.Angles(-math.rad((directions2.f + directions2.b) * 50 * speed2 / upperLimit2), 0, 0)
        end
        directions2 = {f = 0, b = 0, l = 0, r = 0}
        previousDirections2 = {f = 0, b = 0, l = 0, r = 0}
        speed2 = 0
        bodyGyro2:Destroy()
        bodyVelocity2:Destroy()
        LocalPlayer3.Character.Humanoid.PlatformStand = false
        game.Players.LocalPlayer.Character.Animate.Disabled = false
        tpwalking = false
    end
end)

local connection

upButton.MouseButton1Down:connect(function()
    connection = upButton.MouseEnter:connect(function()
        while connection do
            wait()
            game.Players.LocalPlayer.Character.HumanoidRootPart.CFrame = game.Players.LocalPlayer.Character.HumanoidRootPart.CFrame * CFrame.new(0, 1, 0)
        end
    end)
end)

upButton.MouseLeave:connect(function()
    if connection then
        connection:Disconnect()
        connection = nil
    end
end)

local connection2

downButton.MouseButton1Down:connect(function()
    connection2 = downButton.MouseEnter:connect(function()
        while connection2 do
            wait()
            game.Players.LocalPlayer.Character.HumanoidRootPart.CFrame = game.Players.LocalPlayer.Character.HumanoidRootPart.CFrame * CFrame.new(0, -1, 0)
        end
    end)
end)

downButton.MouseLeave:connect(function()
    if connection2 then
        connection2:Disconnect()
        connection2 = nil
    end
end)

game:GetService("Players").LocalPlayer.CharacterAdded:Connect(function(arg)
    wait(0.7)
    game.Players.LocalPlayer.Character.Humanoid.PlatformStand = false
    game.Players.LocalPlayer.Character.Animate.Disabled = false
end)

plusButton.MouseButton1Down:connect(function()
    speeds = speeds + 1
    speedLabel.Text = speeds
    if nowe == true then
        tpwalking = false
        for i4 = 1, speeds do
            spawn(function()
                local Heartbeat2 = game:GetService("RunService").Heartbeat
                tpwalking = true
                local Character4 = game.Players.LocalPlayer.Character
                local Humanoid4 = Character4 and Character4:FindFirstChildWhichIsA("Humanoid")
                while tpwalking and Heartbeat2:Wait() and Character4 and Humanoid4 and Humanoid4.Parent do
                    if Humanoid4.MoveDirection.Magnitude > 0 then
                        Character4:TranslateBy(Humanoid4.MoveDirection)
                    end
                end
            end)
        end
    end
end)

mineButton.MouseButton1Down:connect(function()
    if speeds ~= 1 then
        speeds = speeds - 1
        speedLabel.Text = speeds
        if nowe == true then
            tpwalking = false
            for i5 = 1, speeds do
                spawn(function()
                    local Heartbeat3 = game:GetService("RunService").Heartbeat
                    tpwalking = true
                    local Character5 = game.Players.LocalPlayer.Character
                    local Humanoid5 = Character5 and Character5:FindFirstChildWhichIsA("Humanoid")
                    while tpwalking and Heartbeat3:Wait() and Character5 and Humanoid5 and Humanoid5.Parent do
                        if Humanoid5.MoveDirection.Magnitude > 0 then
                            Character5:TranslateBy(Humanoid5.MoveDirection)
                        end
                    end
                end)
            end
        end
    else
        speedLabel.Text = "cannot be less than 1"
        wait(1)
        speedLabel.Text = speeds
    end
end)

closeButton.MouseButton1Click:Connect(function()
    mainGui:Destroy()
end)

minimizeButton.MouseButton1Click:Connect(function()
    upButton.Visible = false
    downButton.Visible = false
    onofButton.Visible = false
    plusButton.Visible = false
    speedLabel.Visible = false
    mineButton.Visible = false
    minimizeButton.Visible = false
    minimize2Button.Visible = true
    mainGui.Frame.BackgroundTransparency = 1
    closeButton.Position = UDim2.new(0, 0, -1, 57)
end)

minimize2Button.MouseButton1Click:Connect(function()
    upButton.Visible = true
    downButton.Visible = true
    onofButton.Visible = true
    plusButton.Visible = true
    speedLabel.Visible = true
    mineButton.Visible = true
    minimizeButton.Visible = true
    minimize2Button.Visible = false
    mainGui.Frame.BackgroundTransparency = 0
    closeButton.Position = UDim2.new(0, 0, -1, 27)
end)
