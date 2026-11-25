# TvG Havoc Veterancy fix (FA Remastered)

A fix for the **TvG Havoc Veterancy lite** mod (uid `6a36be28-2424-44c9-9d39-2ac2cff84fff`). It contains none of that
mod's files and needs it to be installed and enabled.

## What it changes in play

With TvG on, energy-being beams and the Othuy storm deal their damage again.

TvG gives no veterancy to UNTARGETABLE units (its `Blueprints.lua` skips them), so such a unit never gets the `xp` and
`XpModfier` fields that TvG's `AddXP` and `XPOverTime` count with. Both still run on it. When such a unit hits
something, TvG hands it xp before the hit's damage is dealt; the sum fails (``attempt to perform arithmetic on field
`xp'``, with Lua 5.0's backtick; grep the log for the regex `field .xp.` or `field .XpModfier.`), the error stops the
damage call, and the hit does nothing. A long game logged thousands of these errors.

The fix makes `AddXP` and `XPOverTime` do nothing on a unit without those fields. Every other unit levels as TvG has it.

## Not covered

TvG's `AddLevels` multiplies `bp.Economy.XPperLevel` (its `Unit.lua:204`, called from its `defaultunits.lua:27`) before it
reaches `AddXP`, so an upgraded structure without `XPperLevel` can still throw a different error; this mod does not
change that.

## Games and replays

The fix changes the game, so it is a mod of its own, recorded in each game's mod list like any other. Replays of games
played without it play without it. The interface adds it to new games where TvG Havoc Veterancy lite is enabled.

`test_orders.lua` is a check for `moho64 --sim-lua` (its first lines give the command); the game does not load it.
