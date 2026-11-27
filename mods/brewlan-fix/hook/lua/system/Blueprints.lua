-- BrewLAN fix (FA Remastered), for BrewLAN v84 on today's FAF game data. README.md says what and why.
do
    -- The stock units BrewLAN's UpgradeableToBrewLAN makes upgradeable (its VanillasToUpgrade list). It sets
    -- General.CommandCaps.RULEUCC_Pause on each with no nil check. FAF's urb4203 (Cybran T2 stealth field, upgraded
    -- to BrewLAN's srb4313) has no CommandCaps block, so that line failed, the blueprint load stopped and no game
    -- started (seen 2026-11-27, BrewLAN alone). FAF and the engine read a missing CommandCaps as an empty one
    -- (blueprints-units.lua: CommandCapsHash = {}; the engine's mask 0), so an empty table changes nothing else.
    local upgradedByBrewLAN = {
        'uab4202', 'xsb3202', 'urb1301', 'urb1302', 'urb1303', 'urb4203', 'ueb1301', 'ueb1302', 'ueb1303',
        'uab1301', 'uab1302', 'uab1303', 'sab4102', 'seb4102', 'ssb4102', 'xsb1301', 'xsb1302', 'xsb1303',
    }
    local OldModBlueprintsBrewLANFix = ModBlueprints
    function ModBlueprints(all_blueprints)
        -- Before the earlier ModBlueprints run (BrewLAN's among them), so it comes first whatever the mod order.
        for _, id in upgradedByBrewLAN do
            local bp = all_blueprints.Unit[id]
            if bp and bp.General and not bp.General.CommandCaps then
                bp.General.CommandCaps = {}
            end
        end
        OldModBlueprintsBrewLANFix(all_blueprints)
    end
end
