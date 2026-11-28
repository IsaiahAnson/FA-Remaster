-- FA Remastered: an operation's faction choice while a saved game loads (this file is a hook: the program reads it
-- after the game's /lua/ui/game/factionselect.lua, which stays as it is). A saved game is loaded by playing its
-- orders again behind a picture held (ui/app/game_session.cpp LoadSave): the operation asks again for the player's
-- faction (Sync.RequestPlayerFaction, UserSync.lua), and the record holds the answer the player gave then (the
-- SimCallback FactionSelection), which the simulation gets again at its beat. So the dialog is not shown for a
-- question the record answers; only the skin that answer chose is put on, as its button does. A question the record
-- has no answer for (the game was saved with the dialog open) is shown once the load is over.
local RemasterRequestPlayerFaction = RequestPlayerFaction
local remasterAsked = 0  -- (the faction questions of this interface so far)

-- The skin of faction `key` ('uef', 'aeon', 'cybran', ...), put on as the dialog's button does.
local function RemasterFactionSkin(key)
    if import("/lua/user/prefs.lua").GetOption('skin_change_on_start') == 'no' then return end
    local factions = import("/lua/factions.lua")
    local index = factions.FactionIndexMap and factions.FactionIndexMap[key]
    local faction = index and factions.Factions[index]
    if faction and faction.DefaultSkin then
        import("/lua/ui/uiutil.lua").SetCurrentSkin(faction.DefaultSkin)
    end
end

function RequestPlayerFaction()
    local loading, answers = false, nil
    if moho64ui_SavedGameLoading then loading, answers = moho64ui_SavedGameLoading('FactionSelection') end
    if not loading then
        return RemasterRequestPlayerFaction()
    end
    remasterAsked = remasterAsked + 1
    local answer = answers and answers[remasterAsked]
    if answer and type(answer.Faction) == 'string' then
        LOG("moho64ui: the saved game answers the faction choice already: " .. answer.Faction)
        GetCursor():Hide()  -- (as after the dialog's button: it shows the cursor, the button hides it)
        RemasterFactionSkin(answer.Faction)
        return
    end
    ForkThread(function()
        while moho64ui_SavedGameLoading() do WaitFrames(1) end
        RemasterRequestPlayerFaction()
    end)
end
