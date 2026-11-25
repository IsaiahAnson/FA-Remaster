-- tvg-veterancy-fix check, for moho64 --sim-lua (run once in the sim state after the ticks; LOG lines go to --log).
-- From the repository folder, with an init that mounts the FAF game, the vault's mods (TvG) and this repository's
-- mods/ at /mods/<folder> (the init.lua tools/bench/heavy.py's write_init writes into each run's folder), on the
-- speed test's map (/map: the mods are --mods alone; a --session table's own GameMods would win over --mods):
--
--   MSYS_NO_PATHCONV=1 build-zig/moho64.exe --init <that init> /map /maps/fa_speedtest/fa_speedtest_scenario.lua
--       /diff 2 --seed 1 --mods <uids file> --ticks 10 --quiet --sim-lua mods/tvg-veterancy-fix/test_orders.lua
--       --log tvgfix.log
--
-- Checked 2026-11-25: without the fix the error is logged and health stays 155; with it, 155 -> 105. The error is
-- caught in the engine's OnDamage call, so this chunk runs on to its last line either way.
--
-- <uids file>: without the fix, the one line 6a36be28-2424-44c9-9d39-2ac2cff84fff (TvG Havoc Veterancy lite); with it,
-- that line and then 7d2f4c1e-3a56-4b8f-9e21-0c6d5a8b4f37 (the hooks follow the file's order, so the fix comes last).
-- Without the fix: the log has "attempt to perform arithmetic on field `xp'" (Lua 5.0 quotes with a backtick, so grep
-- the regex "field .xp.") and the two health lines are equal.
-- With the fix: no such error, and "after" is below "before".
--
-- The UNTARGETABLE unit is the instigator: TvG gives the target's xp (its xpPerHp) to the instigator, and an
-- UNTARGETABLE target has no xpPerHp, so damage dealt TO such a unit never reaches its AddXP.
local function Has(bp, cat)
    if not bp or not bp.Categories then return false end
    for _, c in bp.Categories do
        if c == cat then return true end
    end
    return false
end

local stormId = 'xsl0402'  -- the Othuy lightning storm: UNTARGETABLE in stock FA
if not Has(__blueprints[stormId], 'UNTARGETABLE') then
    stormId = nil
    local ids = {}
    for id, bp in __blueprints do
        if type(id) == 'string' and type(bp) == 'table' and bp.BlueprintId and string.lower(bp.BlueprintId) == id
            and Has(bp, 'UNTARGETABLE') and Has(bp, 'MOBILE') then
            table.insert(ids, id)
        end
    end
    table.sort(ids)
    stormId = ids[1]
end
local targetId = 'ual0201'  -- Aeon T1 tank: TvG gives it xpPerHp

local armies = ListArmies()
if not stormId or table.getn(armies) < 1 then
    LOG('tvgfix: cannot run: ' .. (stormId and 'no army' or 'no UNTARGETABLE unit blueprint'))
else
    local armyA = armies[1]
    -- In a one-army session both units share the army; Damage still applies (damage.cpp:179-187 skips only self-damage).
    local armyB = armies[2] or armies[1]
    local w, h = GetMapSize()
    local x, z = w / 2, h / 2
    local storm = CreateUnitHPR(stormId, armyA, x, GetSurfaceHeight(x, z), z, 0, 0, 0)
    local target = CreateUnitHPR(targetId, armyB, x + 5, GetSurfaceHeight(x + 5, z), z, 0, 0, 0)
    if not storm or not target then
        LOG('tvgfix: cannot run: CreateUnitHPR gave ' .. tostring(storm) .. ', ' .. tostring(target))
    else
        LOG('tvgfix: instigator ' .. stormId .. ' xp ' .. tostring(storm.xp) .. ', XpModfier ' .. tostring(storm.XpModfier)
            .. '; target ' .. targetId .. ' xpPerHp ' .. tostring(target:GetBlueprint().Economy.xpPerHp))
        LOG('tvgfix: health before ' .. target:GetHealth())
        Damage(storm, storm:GetPosition(), target, 50, 'Normal')
        LOG('tvgfix: health after ' .. target:GetHealth())
    end
end
