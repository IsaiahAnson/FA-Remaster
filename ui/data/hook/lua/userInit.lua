-- FA Remastered: saved games are ours (ui/user/saved_game.h). The engine cannot write a running simulation out as the original did;
-- a save holds the game's orders so far (its replay, kept as it runs) with the camera and the name, and a load starts the same game
-- again and plays those orders behind a held picture up to the beat saved. moho64ui_SaveGame writes it at once and says whether it
-- worked; the game's dialogs (saveload.lua, QuickSave in gamemain.lua) close their "Saving game..." popup only in this callback, so it
-- is always called, with false and the reason when the save failed ("Save failed! ...").
-- This file is read after the game's /lua/userInit.lua, so after FAF's wrapper of the same function (a cap on the names' length for
-- the original engine's buffers; ours takes any string).
_G.InternalSaveGame = function(filename, friendlyFilename, onCompletionCallback)
    local camera = nil
    local cam = GetCamera and GetCamera('WorldCamera')
    if cam then
        camera = cam:SaveSettings()
    end
    local worked, why = moho64ui_SaveGame(filename, { name = friendlyFilename, camera = camera })
    ForkThread(onCompletionCallback, worked, why)
end
