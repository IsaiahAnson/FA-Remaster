# BrewLAN fix (FA Remastered)

A fix for Balthazar's **BrewLAN** mod, version 84 (uid `25D57D85-7D84-27HT-A501-BR3WL4N000084`), on today's FAF game
data. It contains none of BrewLAN's files and needs it to be installed and enabled. Following the lab's rule for mod
fixes, the original mod is never changed in place; this fix sits beside it and fills in one missing blueprint value
before BrewLAN changes the blueprints.

## What it fixes

BrewLAN's `UpgradeableToBrewLAN` (its `hook/lua/system/Blueprints.lua`) makes 18 stock units upgradeable to BrewLAN
units and sets `General.CommandCaps.RULEUCC_Pause` on each, with no check that `CommandCaps` exists. FAF's urb4203
(Cybran T2 stealth field generator, upgraded to BrewLAN's srb4313) has no `CommandCaps` block. With BrewLAN on, that
line failed, the blueprint load stopped, and no game started. The loading screen ("In Transit") then sat for about two
minutes before the menus came back (seen 2026-11-27; BrewLAN alone is enough).

## What it changes

Before BrewLAN's blueprint changes run, each of those 18 units that has a `General` block but no `CommandCaps` gets an
empty `CommandCaps` table. Today that is urb4203 alone. FAF (`CommandCapsHash`) and the engine (its command mask) both
read a missing `CommandCaps` as an empty one, so the unit behaves as before; BrewLAN then adds its pause command as it
means to.

## Games and replays

The fix changes the game, so it is a mod of its own, recorded in each game's mod list like any other. Replays of games
played without it play without it. The interface adds it to new games where BrewLAN is enabled.
