-- FA Remastered: mods' unit and enhancement icons, whichever mods are on. FAF's UIFile looks in the mods' folders only when
-- its second argument, checkMods, is true, and a mod that replaces UIFile with a function of one argument loses it for every
-- other mod too (Gunship_UEFT3AA: "function UIFile(filespec)"; its one unit found its own icon, every other mod's unit showed
-- default_icon.dds on the build bar). This program's hooks are joined before the mods' (LoadScriptWithHooks), so this function
-- sits under theirs and cannot be told what the caller asked: the icons FAF always asks for that search are known by their path.
-- All other files are looked for as before. Interface only: the sim gets no hook from this folder (ui/app/main.cpp).
-- Reclaim Turret Aggressive ships a picture for its T2 turret only: its T1 and T3 turrets use that one while they have none.
do
    local gameUIFile = UIFile

    local iconStandIns = {
        ['/icons/units/zzl0105_icon.dds'] = '/icons/units/zzl0205_icon.dds',
        ['/icons/units/zzl0305_icon.dds'] = '/icons/units/zzl0205_icon.dds',
    }

    local function IsModdableIcon(filespec)
        return type(filespec) == 'string'
            and (string.find(filespec, '^/icons/units/') or string.find(filespec, '^/game/%a+%-enhancements/'))
    end

    function UIFile(filespec, checkMods)
        local found = gameUIFile(filespec, checkMods or IsModdableIcon(filespec))
        local standIn = iconStandIns[filespec]
        if standIn and not DiskGetFileInfo(found) then
            return gameUIFile(standIn, true)
        end
        return found
    end
end
