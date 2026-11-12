# Build Range x3 fix (FA Remastered)

A fix for the **Build Range x3** mod, version 3 (uid `20c2f36f-6e78-4304-a8e1-fea3ef754d16`). It contains none of that
mod's files and needs it to be installed and enabled.

## What it changes

Build Range x3 raises stock engineers through a `.bp` file, and every other engineer in `ModBlueprints`. To tell them
apart it reads a unit id out of the unit's `Description` (`<LOC uel0001_desc>...`). A modded unit that borrows a stock
unit's description looks like that stock unit and is skipped, so its range is never raised.

| Unit | Before | After |
|---|---|---|
| BlackOps commanders `eel0001`, `eal0001`, `erl0001`, `esl0001` | 10 | 30, as stock commanders |
| Total Mayhem engineer drone `broat1engineerdrone` | 5 | 15, as `xea3204` |

Each such unit gets the range of the stock unit its description names. A range is never lowered, and units that
already match (the SACU presets) are left alone.

## Games and replays

The fix changes the game, so it is a mod of its own, recorded in each game's mod list like any other. Replays of games
played without it play without it. The interface adds it to new games where Build Range x3 is enabled.
