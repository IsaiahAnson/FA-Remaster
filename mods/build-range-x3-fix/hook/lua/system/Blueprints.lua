-- Build Range x3 fix (FA Remastered). The mod decides which engineers to skip by the unit id it reads out of the Description
-- ("<LOC uel0001_desc>..."), because its own .bp file has already raised those stock units. A modded unit that borrows a stock
-- unit's description is skipped with them, and its range is never raised: the four BlackOps commanders stay at 10 (stock commanders
-- get 30) and Total Mayhem's engineer drone at 5 (its stock twin gets 15).
-- So: such a unit gets the range of the stock unit it names. Never lower; the SACU presets, which name a stock SACU and already
-- match it, stay as they are.
local OldModBlueprints = ModBlueprints
function ModBlueprints(all_blueprints)
    OldModBlueprints(all_blueprints)
    local units = all_blueprints.Unit
    for id, unit in units do
        if unit.Categories and table.find(unit.Categories, 'ENGINEER') and not table.find(unit.Categories, 'RALLYPOINT')
            and unit.Description and unit.Economy then
            local named = string.sub(unit.Description, 6, 12)
            local stock = named ~= id and units[named]
            local range = stock and stock.Economy and stock.Economy.MaxBuildDistance
            if range and range > (unit.Economy.MaxBuildDistance or 0) then
                unit.Economy.MaxBuildDistance = range
            end
        end
    end
end
