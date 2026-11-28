-- Saved games (ui/app/game_session.cpp SaveGame / LoadSave, ui/user/saved_game.h): a single-player game is started
-- from the front end (SinglePlayerLaunch.StartCommandLineSession, as the game's own /map does), its commander is sent
-- somewhere, and the game is saved as the game's Save dialog saves it (InternalSaveGame, our userInit.lua). Then:
--   load 1, from the game (the Load dialog in the game menu: LoadSavedGame): the same game starts again behind the
--           picture held and plays its orders up to the beat saved; this file runs again in the new interface (from the
--           preferences' note) and checks it is at the beat saved, with the commander where it was, and that it plays on;
--   load 2, from the main menu: back to the menus (ExitGame), then LoadSavedGame there, and the same checks.
-- The host logs, for each load, "the saved game is loaded: tick <n>, the state as saved (...)": the simulation's state
-- line (its beat, tick and the sum over its entities, the engine's fingerprint) is the one taken as it was saved. The
-- runner checks those two lines are there and that "its state differs" is not.
--   moho64ui --init <init.lua> --prefs <a copy> --import-prefs none --stage frontend --lua ui/tests/savegame.lua
--            --lua-again --game-lua ui/tests/savegame.lua --frames 30000 --log out.log
--            -- /savename test [/savemap SCMP_009 | X1CA_001] [/saveat 20]
-- (from Git Bash with MSYS_NO_PATHCONV=1 and C:/ paths: else its "/..." words are made into paths)
-- /savename is required: the save's name, in the saved games' folder of the --prefs copy's folder (savegames/
-- moho64ui_test/<name>.SCFASaveGame or .SCFACampaignSave, GetSpecialFilePath, as the game's Save dialog names it; a
-- save goes nowhere else). /savemap is a skirmish map (with the computer's rush AI in the
-- other slots) or a campaign operation (difficulty 2, its own faction choice); /saveat is the game time of the save.
-- /savefaction uef (an operation): its faction choice is answered first (the dialog's UEF button), the commander sent
-- once the opening is over, and the save made after that (at /saveat or 10 s after the order, the later); each load
-- then checks the dialog is not made again (the record answers it: our factionselect.lua hook) and the objectives are
-- there.
-- Every check logs "TEST ok ..." or "TEST FAIL ..."; the last line is "TEST done: <n> failed".
local function arg(name)
    local a = GetCommandLineArg(name, 1)
    return a and a[1]
end
local map = arg("/savemap") or "SCMP_009"
local saveName = arg("/savename")
local file = saveName and GetSpecialFilePath("moho64ui_test", saveName,
    string.find(map, "CA_", 1, true) and "CampaignSave" or "SaveGame")
local saveAt = tonumber(arg("/saveat") or "20")
local faction = arg("/savefaction")
local phaseKey = "moho64ui_test_savegame"
local failed = 0
local function check(what, got, want)
    if got == want then
        LOG("TEST ok   " .. what)
    else
        failed = failed + 1
        LOG("TEST FAIL " .. what .. ": got " .. tostring(got) .. ", want " .. tostring(want))
    end
end
local function near(a, b, within) return a ~= nil and b ~= nil and math.abs(a - b) <= within end
local function finish()
    SetPreference(phaseKey, nil)
    SavePreferences()
    LOG("TEST done: " .. failed .. " failed")
    ExitApplication()
end
local function note(n)
    n.failed = failed
    SetPreference(phaseKey, n)
    SavePreferences()
end
local function commander()
    local avatars = GetArmyAvatars and GetArmyAvatars() or {}
    return avatars[1]
end
local function where(u)
    local p = u and u:GetPosition()
    return p and { p[1], p[2], p[3] }
end
local function apart(a, b)
    if not a or not b then return nil end
    return math.sqrt((a[1] - b[1]) * (a[1] - b[1]) + (a[3] - b[3]) * (a[3] - b[3]))
end

if not rawget(_G, "SessionIsActive") or not SessionIsActive() then
    -- a front end: the first (start the game) or the one after load 1 (load the save from the main menu)
    local n = GetPreference(phaseKey)
    if not file then
        LOG("TEST note: no /savename given: skipped")
        finish()
        return
    end
    if n and n.phase == 3 then
        failed = n.failed or 0
        ForkThread(function()
            WaitSeconds(1)
            note(table.merged(n, { phase = 4 }))
            local worked, err, detail = LoadSavedGame(file)
            check("load 2: LoadSavedGame from the main menu takes it", worked, true)
            if not worked then
                LOG("TEST note: " .. tostring(err) .. " " .. tostring(detail))
                finish()
            end
        end)
        return
    end
    if n then  -- (a front end with a note of a game that did not come: stop here)
        failed = n.failed or 0
        check("the game comes after phase " .. tostring(n.phase), false, true)
        finish()
        return
    end
    note({ phase = 1, file = file })
    ForkThread(function()
        WaitSeconds(1)
        local ok, why = pcall(import("/lua/singleplayerlaunch.lua").StartCommandLineSession, map, false)
        check("the game starts (" .. map .. ")", ok, true)
        if not ok then
            LOG("TEST note: " .. tostring(why))
            finish()
        end
    end)
    return
end

-- (as this interface is made: a saved game's orders are still to be played behind the picture held)
local loadingAtStart = moho64ui_SavedGameLoading()
-- the faction dialog's button of /savefaction, caught as it is made (as campaign.lua does), in every interface
local factionButton, factionButtons = nil, 0
if faction then
    local UIUtil = import("/lua/ui/uiutil.lua")
    local makeButton = UIUtil.CreateButton
    UIUtil.CreateButton = function(parent, up, a, b, c, d, e, f)
        local button = makeButton(parent, up, a, b, c, d, e, f)
        if type(up) == "string" and string.find(up, "logo-" .. faction .. "_btn_up", 1, true) then
            factionButton, factionButtons = button, factionButtons + 1
        end
        return button
    end
end
local function objectives()
    local items = 0
    for _ in import("/lua/ui/game/objectives2.lua").controls.objItems or {} do items = items + 1 end
    return items
end

-- the first game: an order, then the save, then load 1
local function first(n)
    check("a single-player game, no replay", SessionIsReplay(), false)
    local focus = GetFocusArmy()
    check("the player has an army", focus > 0, true)
    check("a save with no file is an error", pcall(moho64ui_SaveGame), false)
    -- a save only into the saved games' folder, as a saved game (the path comes from scripts, a mod's among them)
    local outside, outsideWhy = moho64ui_SaveGame(GetSpecialFolder("SaveGame") .. "../outside.SCFASaveGame")
    check("a save outside the saved games' folder is refused", outside, false)
    LOG("TEST note: " .. tostring(outsideWhy))
    local other, otherWhy = moho64ui_SaveGame(GetSpecialFolder("SaveGame") .. "moho64ui_test/notes.txt")
    check("a save that is no saved game's file is refused", other, false)
    LOG("TEST note: " .. tostring(otherWhy))
    check("no saved game loads here", loadingAtStart, false)
    if faction then
        -- the opening's first part ends asking for a faction: answered, then its second part (the commander gates in)
        local waited = 0
        while not factionButton and waited < 120 do
            WaitSeconds(1)
            waited = waited + 1
        end
        check("the operation asks for a faction", factionButton ~= nil, true)
        if not factionButton then
            finish()
            return
        end
        factionButton.OnClick(factionButton)
        waited = 0
        while not moho64ui_Looks().strategicIcons and waited < 90 do
            WaitSeconds(1)
            waited = waited + 1
        end
        LOG(string.format("TEST note: the opening's end at game time %.1f", GetGameTimeSeconds()))
        check("the opening runs to its end", moho64ui_Looks().strategicIcons, true)
        WaitSeconds(2)
    end
    while GetGameTimeSeconds() < 8 do WaitSeconds(0.5) end  -- (the commander gated in: he takes orders)
    local cdr, start, to = commander(), nil, nil
    if cdr then
        -- the commander sent 15 to the side by a right click, as a player sends him: an order in the game's record
        start = where(cdr)
        to = { start[1] + 11, start[2], start[3] + 11 }
        local view = import("/lua/ui/game/worldview.lua").viewLeft
        GetCamera("WorldCamera"):SnapTo(start, nil, 60)
        WaitSeconds(0.5)
        SelectUnits({ cdr })
        WaitSeconds(0.2)
        local at = view:Project(to)
        moho64ui_MouseMove(at.x, at.y)
        WaitSeconds(0.2)
        moho64ui_MouseButton("Right", true, at.x, at.y)
        moho64ui_MouseButton("Right", false, at.x, at.y)
        WaitSeconds(0.5)
        local q = cdr:GetCommandQueue() or {}
        check("the commander takes the move", q[1] ~= nil and q[1].position ~= nil, true)
        SelectUnits(nil)
    else
        LOG("TEST note: no commander yet (an operation's opening): no order given")
    end
    local saveTime = faction and math.max(saveAt, GetGameTimeSeconds() + 10) or saveAt
    while GetGameTimeSeconds() < saveTime do WaitSeconds(0.5) end
    if faction then check("the first mission's objectives are shown before the save", objectives() > 0, true) end
    local done, worked, why = false, nil, nil
    local tick = GameTick()
    local at = where(cdr)
    InternalSaveGame(file, "savegame test", function(w, e)
        done, worked, why = true, w, e
    end)
    local waited = 0
    while not done and waited < 50 do
        WaitFrames(1)
        waited = waited + 1
    end
    check("InternalSaveGame calls back", done, true)
    check("and the save worked", worked, true)
    if not worked then
        LOG("TEST note: " .. tostring(why))
        finish()
        return
    end
    LOG(string.format("TEST note: saved at tick %d (game time %.1f)", tick, GetGameTimeSeconds()))
    if start and at then
        LOG(string.format("TEST note: the commander %.1f from his start", apart(start, at)))
        check("the commander moved before the save", apart(start, at) > 8, true)
    end
    local bad, badWhy = LoadSavedGame(file .. ".missing")
    check("a missing save is not loaded", bad, false)
    LOG("TEST note: " .. tostring(badWhy))
    note({ phase = 2, file = file, tick = tick, focus = focus, start = start, at = at })
    local ok, err, detail = LoadSavedGame(file)
    check("load 1: LoadSavedGame in the game takes it", ok, true)
    if not ok then
        LOG("TEST note: " .. tostring(err) .. " " .. tostring(detail))
        finish()
    end
    -- (the host ends this game between two frames and starts the save: this interface goes)
end

-- a loaded game (load 1 or load 2): made while the orders are played behind the picture held
local function loaded(n, which)
    check(which .. ": a single-player game again, no replay", SessionIsReplay(), false)
    check(which .. ": the same army", GetFocusArmy(), n.focus)
    check(which .. ": the interface knows a saved game loads", loadingAtStart, true)
    local waited = 0
    while GameTick() < n.tick and waited < 6000 do
        WaitFrames(1)
        waited = waited + 1
    end
    LOG(string.format("TEST note: %s: tick %d after %d frames (saved at %d)", which, GameTick(), waited, n.tick))
    check(which .. ": it reaches the beat saved", GameTick() >= n.tick, true)
    check(which .. ": and stands there, not past it", near(GameTick(), n.tick, 15), true)
    if n.at then
        local now = where(commander())
        LOG(string.format("TEST note: %s: the commander %.2f from where he was saved", which, apart(now, n.at) or -1))
        check(which .. ": the commander is where he was saved", (apart(now, n.at) or 99) < 1, true)
    end
    -- (the picture is held a few seconds more, the interface settling, as after a jump back: then the game goes on)
    waited = 0
    while GameTick() <= n.tick + 10 and waited < 30 do
        WaitSeconds(1)
        waited = waited + 1
    end
    LOG(string.format("TEST note: %s: tick %d %d s later", which, GameTick(), waited))
    check(which .. ": the game plays on", GameTick() > n.tick + 10, true)
    check(which .. ": and the load is over", moho64ui_SavedGameLoading(), false)
    if faction then
        WaitSeconds(2)
        check(which .. ": the faction choice is not asked again (the record answers it)", factionButtons, 0)
        LOG("TEST note: " .. which .. ": " .. objectives() .. " objective(s) shown")
        check(which .. ": the mission's objectives are shown", objectives() > 0, true)
        check(which .. ": the strategic icons are on (the opening is over)", moho64ui_Looks().strategicIcons, true)
    end
end

ForkThread(function()
    local n = GetPreference(phaseKey)
    failed = n and n.failed or 0
    if n and n.phase == 1 then
        first(n)
    elseif n and n.phase == 2 then
        loaded(n, "load 1")
        note(table.merged(n, { phase = 3 }))
        ExitGame()  -- (back to the menus: --lua-again runs this file there, for load 2)
    elseif n and n.phase == 4 then
        loaded(n, "load 2")
        finish()
    else
        check("a game with the test's note", n ~= nil, true)
        finish()
    end
end)
