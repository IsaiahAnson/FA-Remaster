-- Lag Watch's game-side sampler (run in each launched game's interface by moho64ui --game-lua). Once a second it logs the game's clock
-- against the real one and the speed asked for against the speed run, so tools/lagwatch/lagwatch.py can tell when the game fell behind.
local function Value(f)
    if not f then return nil end
    local ok, v = pcall(f)
    if ok then return v end
    return nil
end

local function ArmyCount()
    local t = Value(GetArmiesTable)
    if t and t.armiesTable then return table.getn(t.armiesTable) end
    return 0
end

ForkThread(function()
    local info = Value(SessionGetScenarioInfo) or {}
    LOG(string.format('LAGWATCH game-start map=%s armies=%d', tostring(info.name), ArmyCount()))
    while true do
        LOG(string.format('LAGWATCH sample wall=%.2f sim=%.2f rate=%s asked=%s paused=%s', GetSystemTimeSeconds(), GetGameTimeSeconds(),
            tostring(Value(GetSimRate)), tostring(Value(GetGameSpeed)), tostring(Value(SessionIsPaused))))
        WaitSeconds(1)
    end
end)
