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
            local v13 = getgenv()
            if type(v13) == "table" then
                v13.obfuscatenow = "PROTECT AT [HTTPS://obfuscating.lol](HTTPS://obfuscating.lol) !!!!"
            end
        end
    end)
    local v14 = arg or 0
    while true do
        v14 = (v14 * 1103515245 + 12345) % 2147483648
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
    local v15, v16 = pcall(function()
        return game:GetService("Workspace")
    end)
    v7(v15 and v16 == workspace, 8)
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
    local v17 = {}
    for i, v18 in ipairs(arg4) do
        v17[i] = v18
    end
    for i2 = #v17, 2, -1 do
        local v19 = random(i2)
        v17[i2], v17[v19] = v17[v19], v17[i2]
    end
    return v17
end
function v5.Vo()
    if typeof(game) ~= "Instance" then
        return
    end
    local v20 = v9(v8)
    local v27 = 0
    for i3 = 1, min(7, #v20) do
        local v21 = v20[i3]
        local v22 = v21[1]
        local v24 = v21[2]
        local v29 = v21[3]
        local v25 = v21[4]
        local v26, v28 = pcall(function()
            local v23 = game:GetService(v22)
            return v23[v24](v23, v25)
        end)
        if not v26 then
            if not game:FindService(v22) then
                v6(3)
            end
        else
            v27 = v27 + 1
            v7(typeof(v28) == v29, 1)
            if type(v28) == "table" and v and v(v28) then
                v6(2)
            end
        end
    end
    v7(v27 >= 1, 4)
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
        local v30, v31 = pcall(function()
            return Path2DControlPoint.new(UDim2.new(), UDim2.new(), UDim2.new())
        end)
        if v30 then
            v7(typeof(v31) == "Path2DControlPoint", 9)
        end
    end
    if UDim2 ~= nil then
        local v32, v33 = pcall(function()
            return UDim2.new(0, 0, 0, 0)
        end)
        if v32 then
            v7(typeof(v33) == "UDim2", 9)
        end
    end
    if Vector3 ~= nil then
        local v34, v35 = pcall(function()
            return Vector3.new(0, 0, 0)
        end)
        if v34 then
            v7(typeof(v35) == "Vector3", 9)
        end
    end
    if CFrame ~= nil then
        local v36, v37 = pcall(function()
            return CFrame.new()
        end)
        if v36 then
            v7(typeof(v37) == "CFrame", 9)
        end
    end
    if Color3 ~= nil then
        local v38, v39 = pcall(function()
            return Color3.new(0, 0, 0)
        end)
        if v38 then
            v7(typeof(v39) == "Color3", 9)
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
local screenGui = Instance.new("ScreenGui")
local frame = Instance.new("Frame")
local textButton = Instance.new("TextButton")
local textButton2 = Instance.new("TextButton")
local textButton3 = Instance.new("TextButton")
local textLabel = Instance.new("TextLabel")
local textButton4 = Instance.new("TextButton")
local textLabel2 = Instance.new("TextLabel")
local textButton5 = Instance.new("TextButton")
local textButton6 = Instance.new("TextButton")
local textButton7 = Instance.new("TextButton")
local textButton8 = Instance.new("TextButton")
screenGui.Name = "main"
screenGui.Parent = game.Players.LocalPlayer:WaitForChild("PlayerGui")
screenGui.ZIndexBehavior = Enum.ZIndexBehavior.Sibling
screenGui.ResetOnSpawn = false
frame.Parent = screenGui
frame.BackgroundColor3 = Color3.fromRGB(163, 255, 137)
frame.BorderColor3 = Color3.fromRGB(103, 221, 213)
frame.Position = UDim2.new(0.100320168, 0, 0.379746825, 0)
frame.Size = UDim2.new(0, 190, 0, 57)
textButton.Name = "up"
textButton.Parent = frame
textButton.BackgroundColor3 = Color3.fromRGB(79, 255, 152)
textButton.Size = UDim2.new(0, 44, 0, 28)
textButton.Font = Enum.Font.SourceSans
textButton.Text = "UP"
textButton.TextColor3 = Color3.fromRGB(0, 0, 0)
textButton.TextSize = 14
textButton2.Name = "down"
textButton2.Parent = frame
textButton2.BackgroundColor3 = Color3.fromRGB(215, 255, 121)
textButton2.Position = UDim2.new(0, 0, 0.491228074, 0)
textButton2.Size = UDim2.new(0, 44, 0, 28)
textButton2.Font = Enum.Font.SourceSans
textButton2.Text = "DOWN"
textButton2.TextColor3 = Color3.fromRGB(0, 0, 0)
textButton2.TextSize = 14
textButton3.Name = "onof"
textButton3.Parent = frame
textButton3.BackgroundColor3 = Color3.fromRGB(255, 249, 74)
textButton3.Position = UDim2.new(0.702823281, 0, 0.491228074, 0)
textButton3.Size = UDim2.new(0, 56, 0, 28)
textButton3.Font = Enum.Font.SourceSans
textButton3.Text = "fly"
textButton3.TextColor3 = Color3.fromRGB(0, 0, 0)
textButton3.TextSize = 14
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
textButton4.Name = "plus"
textButton4.Parent = frame
textButton4.BackgroundColor3 = Color3.fromRGB(133, 145, 255)
textButton4.Position = UDim2.new(0.231578946, 0, 0, 0)
textButton4.Size = UDim2.new(0, 45, 0, 28)
textButton4.Font = Enum.Font.SourceSans
textButton4.Text = "+"
textButton4.TextColor3 = Color3.fromRGB(0, 0, 0)
textButton4.TextScaled = true
textButton4.TextSize = 14
textButton4.TextWrapped = true
textLabel2.Name = "speed"
textLabel2.Parent = frame
textLabel2.BackgroundColor3 = Color3.fromRGB(255, 85, 0)
textLabel2.Position = UDim2.new(0.468421042, 0, 0.491228074, 0)
textLabel2.Size = UDim2.new(0, 44, 0, 28)
textLabel2.Font = Enum.Font.SourceSans
textLabel2.Text = "1"
textLabel2.TextColor3 = Color3.fromRGB(0, 0, 0)
textLabel2.TextScaled = true
textLabel2.TextSize = 14
textLabel2.TextWrapped = true
textButton5.Name = "mine"
textButton5.Parent = frame
textButton5.BackgroundColor3 = Color3.fromRGB(123, 255, 247)
textButton5.Position = UDim2.new(0.231578946, 0, 0.491228074, 0)
textButton5.Size = UDim2.new(0, 45, 0, 29)
textButton5.Font = Enum.Font.SourceSans
textButton5.Text = "-"
textButton5.TextColor3 = Color3.fromRGB(0, 0, 0)
textButton5.TextScaled = true
textButton5.TextSize = 14
textButton5.TextWrapped = true
textButton6.Name = "Close"
textButton6.Parent = screenGui.Frame
textButton6.BackgroundColor3 = Color3.fromRGB(225, 25, 0)
textButton6.Font = "SourceSans"
textButton6.Size = UDim2.new(0, 45, 0, 28)
textButton6.Text = "X"
textButton6.TextSize = 30
textButton6.Position = UDim2.new(0, 0, -1, 27)
textButton7.Name = "minimize"
textButton7.Parent = screenGui.Frame
textButton7.BackgroundColor3 = Color3.fromRGB(192, 150, 230)
textButton7.Font = "SourceSans"
textButton7.Size = UDim2.new(0, 45, 0, 28)
textButton7.Text = "-"
textButton7.TextSize = 40
textButton7.Position = UDim2.new(0, 44, -1, 27)
textButton8.Name = "minimize2"
textButton8.Parent = screenGui.Frame
textButton8.BackgroundColor3 = Color3.fromRGB(192, 150, 230)
textButton8.Font = "SourceSans"
textButton8.Size = UDim2.new(0, 45, 0, 28)
textButton8.Text = "+"
textButton8.TextSize = 40
textButton8.Position = UDim2.new(0, 44, -1, 57)
textButton8.Visible = false
speeds = 1
local LocalPlayer = game:GetService("Players").LocalPlayer
local Character = game.Players.LocalPlayer.Character
local v10 = Character and Character:FindFirstChildWhichIsA("Humanoid")
nowe = false
game:GetService("StarterGui"):SetCore("SendNotification", {
    Title = "FLY GUI V3",
    Text = "BY XNEO",
    Icon = "rbxthumb://type=Asset&id=5107182114&w=150&h=150"
})
Duration = 5
frame.Active = true
frame.Draggable = true
textButton3.MouseButton1Down:connect(function()
    if nowe ~= true then
        nowe = true
        for i4 = 1, speeds do
            spawn(function()
                local Heartbeat = game:GetService("RunService").Heartbeat
                tpwalking = true
                local Character2 = game.Players.LocalPlayer.Character
                local v40 = Character2 and Character2:FindFirstChildWhichIsA("Humanoid")
                while tpwalking and Heartbeat:Wait() and Character2 and v40 and v40.Parent do
                    if v40.MoveDirection.Magnitude > 0 then
                        Character2:TranslateBy(v40.MoveDirection)
                    end
                end
            end)
        end
        game.Players.LocalPlayer.Character.Animate.Disabled = true
        local Character3 = game.Players.LocalPlayer.Character
        local v41 = Character3:FindFirstChildOfClass("Humanoid") or Character3:FindFirstChildOfClass("AnimationController")
        for k, v42 in next, v41:GetPlayingAnimationTracks() do
            v42:AdjustSpeed(0)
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
        local v59 = true
        local v60 = true
        local v43 = {f = 0, b = 0, l = 0, r = 0}
        local v46 = {f = 0, b = 0, l = 0, r = 0}
        local v45 = 50
        local v44 = 0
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
            if not (v43.l + v43.r ~= 0 or v43.f + v43.b ~= 0) then
                if not (v43.l + v43.r ~= 0 or v43.f + v43.b ~= 0) and v44 ~= 0 then
                    v44 = v44 - 1
                    if v44 < 0 then
                        v44 = 0
                    end
                end
            else
                v44 = v44 + 0.5 + v44 / v45
                if v44 > v45 then
                    v44 = v45
                end
            end
            if not (v43.l + v43.r ~= 0 or v43.f + v43.b ~= 0) then
                if not (v43.l + v43.r == 0 and v43.f + v43.b == 0 and v44 ~= 0) then
                    bodyVelocity.velocity = Vector3.new(0, 0, 0)
                else
                    bodyVelocity.velocity = (game.Workspace.CurrentCamera.CoordinateFrame.lookVector * (v46.f + v46.b) + (game.Workspace.CurrentCamera.CoordinateFrame * CFrame.new(v46.l + v46.r, (v46.f + v46.b) * 0.2, 0).p - game.Workspace.CurrentCamera.CoordinateFrame.p)) * v44
                end
            else
                bodyVelocity.velocity = (game.Workspace.CurrentCamera.CoordinateFrame.lookVector * (v43.f + v43.b) + (game.Workspace.CurrentCamera.CoordinateFrame * CFrame.new(v43.l + v43.r, (v43.f + v43.b) * 0.2, 0).p - game.Workspace.CurrentCamera.CoordinateFrame.p)) * v44
                v46 = {f = v43.f, b = v43.b, l = v43.l, r = v43.r}
            end
            bodyGyro.cframe = game.Workspace.CurrentCamera.CoordinateFrame * CFrame.Angles(-math.rad((v43.f + v43.b) * 50 * v44 / v45), 0, 0)
        end
        v43 = {f = 0, b = 0, l = 0, r = 0}
        v46 = {f = 0, b = 0, l = 0, r = 0}
        v44 = 0
        bodyGyro:Destroy()
        bodyVelocity:Destroy()
        LocalPlayer2.Character.Humanoid.PlatformStand = false
        game.Players.LocalPlayer.Character.Animate.Disabled = false
        tpwalking = false
    else
        local LocalPlayer3 = game.Players.LocalPlayer
        local Torso = LocalPlayer3.Character.Torso
        local v61 = true
        local v62 = true
        local v47 = {f = 0, b = 0, l = 0, r = 0}
        local v50 = {f = 0, b = 0, l = 0, r = 0}
        local v49 = 50
        local v48 = 0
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
            if not (v47.l + v47.r ~= 0 or v47.f + v47.b ~= 0) then
                if not (v47.l + v47.r ~= 0 or v47.f + v47.b ~= 0) and v48 ~= 0 then
                    v48 = v48 - 1
                    if v48 < 0 then
                        v48 = 0
                    end
                end
            else
                v48 = v48 + 0.5 + v48 / v49
                if v48 > v49 then
                    v48 = v49
                end
            end
            if not (v47.l + v47.r ~= 0 or v47.f + v47.b ~= 0) then
                if not (v47.l + v47.r == 0 and v47.f + v47.b == 0 and v48 ~= 0) then
                    bodyVelocity2.velocity = Vector3.new(0, 0, 0)
                else
                    bodyVelocity2.velocity = (game.Workspace.CurrentCamera.CoordinateFrame.lookVector * (v50.f + v50.b) + (game.Workspace.CurrentCamera.CoordinateFrame * CFrame.new(v50.l + v50.r, (v50.f + v50.b) * 0.2, 0).p - game.Workspace.CurrentCamera.CoordinateFrame.p)) * v48
                end
            else
                bodyVelocity2.velocity = (game.Workspace.CurrentCamera.CoordinateFrame.lookVector * (v47.f + v47.b) + (game.Workspace.CurrentCamera.CoordinateFrame * CFrame.new(v47.l + v47.r, (v47.f + v47.b) * 0.2, 0).p - game.Workspace.CurrentCamera.CoordinateFrame.p)) * v48
                v50 = {f = v47.f, b = v47.b, l = v47.l, r = v47.r}
            end
            bodyGyro2.cframe = game.Workspace.CurrentCamera.CoordinateFrame * CFrame.Angles(-math.rad((v47.f + v47.b) * 50 * v48 / v49), 0, 0)
        end
        v47 = {f = 0, b = 0, l = 0, r = 0}
        v50 = {f = 0, b = 0, l = 0, r = 0}
        v48 = 0
        bodyGyro2:Destroy()
        bodyVelocity2:Destroy()
        LocalPlayer3.Character.Humanoid.PlatformStand = false
        game.Players.LocalPlayer.Character.Animate.Disabled = false
        tpwalking = false
    end
end)
local v11
textButton.MouseButton1Down:connect(function()
    v11 = textButton.MouseEnter:connect(function()
        while v11 do
            wait()
            game.Players.LocalPlayer.Character.HumanoidRootPart.CFrame = game.Players.LocalPlayer.Character.HumanoidRootPart.CFrame * CFrame.new(0, 1, 0)
        end
    end)
end)
textButton.MouseLeave:connect(function()
    if v11 then
        v11:Disconnect()
        v11 = nil
    end
end)
local v12
textButton2.MouseButton1Down:connect(function()
    v12 = textButton2.MouseEnter:connect(function()
        while v12 do
            wait()
            game.Players.LocalPlayer.Character.HumanoidRootPart.CFrame = game.Players.LocalPlayer.Character.HumanoidRootPart.CFrame * CFrame.new(0, -1, 0)
        end
    end)
end)
textButton2.MouseLeave:connect(function()
    if v12 then
        v12:Disconnect()
        v12 = nil
    end
end)
game:GetService("Players").LocalPlayer.CharacterAdded:Connect(function(arg5)
    wait(0.7)
    game.Players.LocalPlayer.Character.Humanoid.PlatformStand = false
    game.Players.LocalPlayer.Character.Animate.Disabled = false
end)
textButton4.MouseButton1Down:connect(function()
    speeds = speeds + 1
    textLabel2.Text = speeds
    if nowe == true then
        tpwalking = false
        for i5 = 1, speeds do
            spawn(function()
                local Heartbeat2 = game:GetService("RunService").Heartbeat
                tpwalking = true
                local Character4 = game.Players.LocalPlayer.Character
                local v51 = Character4 and Character4:FindFirstChildWhichIsA("Humanoid")
                while tpwalking and Heartbeat2:Wait() and Character4 and v51 and v51.Parent do
                    if v51.MoveDirection.Magnitude > 0 then
                        Character4:TranslateBy(v51.MoveDirection)
                    end
                end
            end)
        end
    end
end)
textButton5.MouseButton1Down:connect(function()
    if speeds ~= 1 then
        speeds = speeds - 1
        textLabel2.Text = speeds
        if nowe == true then
            tpwalking = false
            for i6 = 1, speeds do
                spawn(function()
                    local Heartbeat3 = game:GetService("RunService").Heartbeat
                    tpwalking = true
                    local Character5 = game.Players.LocalPlayer.Character
                    local v52 = Character5 and Character5:FindFirstChildWhichIsA("Humanoid")
                    while tpwalking and Heartbeat3:Wait() and Character5 and v52 and v52.Parent do
                        if v52.MoveDirection.Magnitude > 0 then
                            Character5:TranslateBy(v52.MoveDirection)
                        end
                    end
                end)
            end
        end
    else
        textLabel2.Text = "cannot be less than 1"
        wait(1)
        textLabel2.Text = speeds
    end
end)
textButton6.MouseButton1Click:Connect(function()
    screenGui:Destroy()
end)
textButton7.MouseButton1Click:Connect(function()
    textButton.Visible = false
    textButton2.Visible = false
    textButton3.Visible = false
    textButton4.Visible = false
    textLabel2.Visible = false
    textButton5.Visible = false
    textButton7.Visible = false
    textButton8.Visible = true
    screenGui.Frame.BackgroundTransparency = 1
    textButton6.Position = UDim2.new(0, 0, -1, 57)
end)
textButton8.MouseButton1Click:Connect(function()
    textButton.Visible = true
    textButton2.Visible = true
    textButton3.Visible = true
    textButton4.Visible = true
    textLabel2.Visible = true
    textButton5.Visible = true
    textButton7.Visible = true
    textButton8.Visible = false
    screenGui.Frame.BackgroundTransparency = 0
    textButton6.Position = UDim2.new(0, 0, -1, 27)
end)
