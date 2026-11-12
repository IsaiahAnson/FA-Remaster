-- FA Remastered: a save that cannot happen says so. This engine cannot save a simulation yet (docs/ui-roadmap.md; LoadSavedGame
-- reports the same), and its InternalSaveGame is a stub that never calls back. The game's "Saving game..." popup has no button and
-- only that callback closes it (saveload.lua, QuickSave in gamemain.lua), so asking for a save left it up until the program was closed.
-- The callback now gets what a failed save gets, false and the reason, and the game's own dialog shows it ("Save failed! ...").
-- This file is read after the game's /lua/userInit.lua, so after FAF's wrapper of the same function. It goes when saved games are built.
_G.InternalSaveGame = function(filename, friendlyFilename, onCompletionCallback)
    ForkThread(onCompletionCallback, false, "Saved games are not available in FA Remastered yet. Your game is still running.")
end
