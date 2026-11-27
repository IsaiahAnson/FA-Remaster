-- zombies-fix check, for moho64 --sim-lua (run once in the sim state after the ticks; LOG lines go to --log, each
-- starting "zombiesfix:"). From the repository folder, with an init that runs speedtest/init_speedtest_faf.lua (it
-- mounts the vault's mods, Zombies among them, at /mods/<folder>) and then mounts this folder at /mods/zombies-fix:
--
--   MSYS_NO_PATHCONV=1 build-zig/moho64.exe --init <that init> /map /maps/fa_speedtest/fa_speedtest_scenario.lua
--       /diff 2 --seed 1 --mods <uids file> --ticks 10 --quiet --sim-lua mods/zombies-fix/test_zombies.lua
--       --log zombiesfix.log
--
-- <uids file>: without the fix, the one line 90292fb8-cab5-4f48-9e76-d9066119bc89 (Zombies v7); with it, that line
-- and then c3446c95-1309-4551-9af5-b79ce8bd40a2 (the hooks follow the file's order, so the fix comes last).
-- A /map session has no Zombies lobby options, as a game whose lobby never offered them, and no unit before the
-- first tick, so Zombies' setup runs before /lua/sim/unit.lua loads.
--   0. Setup after the ticks, and a hit. Without the fix: not set up (a missing option stops it), the hit deals
--      nothing. With it: set up (defaults; the flag Zombies' unit hook clears put back), the hit deals 50.
--      Without the fix the options then get Zombies' defaults and its setup runs again, for steps 1 to 4.
--   1. The killing blow on a zombie-army unit that is not a zombie yet: it rises at full health, a zombie (Zombies'
--      own mechanic), with and without the fix.
--   2. A zombie-army unit finishing its build. Without the fix it stays a plain unit (its first killing blow heals
--      it to full); with it, a zombie.
--   3. The zombie commander's decay loop. Without the fix it starts (here an error: it waits outside a thread); with
--      the fix it returns at once.
--   4. Zombie slot 99, which no army has. Without the fix: set up false, the wait flag Zombies' units read unset,
--      the hit deals nothing. With it: the flag set, the hit deals 50.
local function Say(text) LOG('zombiesfix: ' .. text) end

local armies = ListArmies()
local w, h = GetMapSize()
local x, z = w / 2, h / 2
local function Make(id, army, dx)
    return CreateUnitHPR(id, army, x + dx, GetSurfaceHeight(x + dx, z), z, 0, 0, 0)
end
local function Hit(instigator, target, amount)
    local before = target:GetHealth()
    local ok, msg = pcall(Damage, instigator, target:GetPosition(), target, amount, 'Normal')
    return before .. ' -> ' .. target:GetHealth() .. (ok and '' or (' (error: ' .. tostring(msg) .. ')'))
end

if table.getn(armies) < 2 then
    Say('cannot run: ' .. table.getn(armies) .. ' armies')
else
    Say('0: after the ticks: set up ' .. tostring(ScenarioInfo.ZombiesInitilized) .. ', options ZombieArmy '
        .. tostring(ScenarioInfo.Options.ZombieArmy))
    local a, b = Make('uel0201', armies[2], 0), Make('uel0201', armies[2], 3)
    Say('0: a hit of 50: health ' .. Hit(a, b, 50))

    if not ScenarioInfo.ZombiesInitilized then
        local o = ScenarioInfo.Options
        o.ZombieArmy, o.VampirePercentage, o.ZombieSpeed, o.ZombieDecay, o.ZombieBuildRate = '1', '0', 'Normal', 'None', '1'
        ZombieSimThread()
        Say('0: options set, setup run again: set up ' .. tostring(ScenarioInfo.ZombiesInitilized))
    end

    local zombie = ScenarioInfo.Zombie
    local zArmy = zombie and zombie.ArmyName
    local other
    for _, army in armies do
        if army ~= zArmy then other = army break end
    end
    if not ScenarioInfo.ZombiesInitilized or not other then
        Say('cannot run steps 1-4: Zombies is not set up')
    else
        -- 1
        local hunter = Make('uel0201', other, 6)
        local victim = Make('ual0201', zArmy, 9)
        victim.IsZombie = false
        local max = victim:GetMaxHealth()
        Say('1: hunter ' .. other .. ', victim ' .. zArmy .. ', enemies ' .. tostring(IsEnemy(hunter.Army, victim.Army)))
        Say('1: half its health: ' .. Hit(hunter, victim, max / 2))
        Say('1: killing blow: health ' .. Hit(hunter, victim, max) .. ' of ' .. max .. ', dead ' .. tostring(victim.Dead)
            .. ', zombie ' .. tostring(victim.IsZombie))

        -- 2
        local built = Make('ual0201', zArmy, 12)
        built.IsZombie = false
        built:OnStopBeingBuilt(nil, 'Land')
        Say('2: zombie-army unit finished building: zombie ' .. tostring(built.IsZombie))

        -- 3
        local commander = Make('ual0001', zArmy, 15)
        local ok, msg = pcall(commander.DecayUnitLoop, commander)
        Say('3: zombie commander decay loop: ' .. (ok and 'returned at once' or ('started (' .. tostring(msg) .. ')')))

        -- 4
        ScenarioInfo.Options.ZombieArmy = '99'
        ScenarioInfo.ZombiesInitilized = false
        ScenarioInfo.ZombiesFailedToInit = false
        ScenarioInfo.ZombiesFixSetup = nil
        local ok4, msg4 = pcall(ZombieSimThread)
        Say('4: slot 99: set up ' .. tostring(ScenarioInfo.ZombiesInitilized) .. ', wait flag ZombiesFailedToInit '
            .. tostring(ScenarioInfo.ZombiesFailedToInit) .. (ok4 and '' or (', error ' .. tostring(msg4))))
        local target = Make('uel0201', other, 18)
        Say('4: a hit of 50: health ' .. Hit(hunter, target, 50))
    end
end
