-- Zombies fix (FA Remastered), the setup side; README.md has the whole list. Zombies' BeginSession forks
-- ZombieSimThread by name, so this one runs in its place:
--  * A Zombies lobby option missing from the game's options gets the default of Zombies' lobbyoptions.lua; Zombies'
--    own setup errors on a missing one (it joins it into a log line) and the game then runs with zombies never set up.
--  * When setup fails anyway (no army in the chosen slot, an unknown option value), ScenarioInfo.ZombiesFailedToInit
--    is set: the flag Zombies' units wait on (its setup sets ZombiesFailedToInitilized, so each unit's waiting thread
--    ran all game). The game goes on without zombies; the unit side of this fix deals stock damage, leaves stock wrecks.
--  * ScenarioInfo.ZombiesFixSetup records the result ('ok' or 'failed') for the unit side, which puts the flags back
--    when Zombies' unit hook clears them after this has run.
--  * The vampire income runs from here: Zombies' thread is imported from /mods/Zombies only (a copy in a folder of
--    another name has none), and it never pays for an army's first kill.
do
local defaults = {
    ZombieArmy = '1', VampirePercentage = '0', ZombieSpeed = 'Normal', ZombieDecay = 'None', ZombieBuildRate = '1',
}

-- Each tenth of a second, every army in the game gets the given share of the mass and energy value of the enemy
-- units it destroyed since the last pass (Zombies' VampireResourceThread, its first kill paid too).
local function VampireThread(share)
    local last = {}
    while true do
        WaitSeconds(0.1)
        for army, brain in pairs(ArmyBrains) do
            if not ArmyIsOutOfGame(army) then
                local mass = brain:GetArmyStat('Enemies_MassValue_Destroyed', 0.0).Value
                local energy = brain:GetArmyStat('Enemies_EnergyValue_Destroyed', 0.0).Value
                local seen = last[army]
                if not seen then
                    last[army] = { mass = 0, energy = 0 }
                    seen = last[army]
                end
                if mass > seen.mass then brain:GiveResource('MASS', (mass - seen.mass) * share) end
                if energy > seen.energy then brain:GiveResource('ENERGY', (energy - seen.energy) * share) end
                seen.mass = mass
                seen.energy = energy
            end
        end
    end
end

function ZombieSimThread()
    LOG('::Zombies:: Starting sim thread')
    local options = ScenarioInfo.Options
    for key, value in pairs(defaults) do
        if options[key] == nil then
            options[key] = value
            LOG('::Zombies fix:: lobby option ' .. key .. ' not set; using ' .. value)
        end
    end
    local ok, msg = pcall(function()
        SetZombiesSettings()
        FindZombieArmy()
    end)
    -- Zombies is set up once FindZombieArmy has found its army, even if a log line after that failed.
    if not ScenarioInfo.ZombiesInitilized then
        ScenarioInfo.ZombiesFixSetup = 'failed'
        ScenarioInfo.ZombiesFailedToInit = true
        WARN('::Zombies fix:: zombies are off for this game: '
            .. (ok and ('no army in slot ' .. tostring(options.ZombieArmy)) or tostring(msg)))
        return
    end
    ScenarioInfo.ZombiesFixSetup = 'ok'
    if not ok then WARN('::Zombies fix:: Zombies\' setup: ' .. tostring(msg)) end
    Sync.zAlert = { 'Welcome', 'to the Zombie horde...' }
    local share = ScenarioInfo.Zombie.VampirePercentage
    if share and share > 0 then ForkThread(VampireThread, share) end
end
end
