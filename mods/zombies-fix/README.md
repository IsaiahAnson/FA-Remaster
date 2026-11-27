# Zombies fix (FA Remastered)

A fix for the **Zombies** mod, v7 (uid `90292fb8-cab5-4f48-9e76-d9066119bc89`, github.com/douglasg14b/FAF-Zombies). It
contains none of that mod's files and needs it to be installed and enabled.

## What it changes in play

- **Hits always deal damage.** Zombies drops every hit on every unit, and leaves no wrecks, until its setup has found
  the zombie army, and for the whole game when its setup fails. Setup fails on a Zombies lobby option the game does not
  have (they sit under AI Options; Zombies' setup errors on a missing one) or on a zombie slot no player has. Now a
  missing option gets Zombies' own default (slot 1 is the zombie, vampire 0%, normal speed, no decay, build rate 1x),
  and while zombies are not set up, damage and wrecks are as without Zombies.
- **Zombies stays on once set up.** Zombies' unit script turns its "set up" flag off when it loads. In a game with no
  unit before the first tick it loads after setup, so nothing took damage all game. The fix puts the flag back.
- **The zombie player's units die once.** Zombies' README: "Zombie players units are zombified by default now. This
  means they only die once". A unit the zombie player builds was skipped (it is still being built when it is created),
  so its killing blow healed it to full health instead. Such units now become zombies when they finish building.
- **With timed decay, the zombie commander does not decay.** It died within the decay time and took the zombie player
  out of the game.
- When setup fails, Zombies' units stop waiting for it: each unit had a thread checking ten times a second all game,
  because Zombies sets a flag of another name.
- Vampire income is paid for every kill, the first one too, wherever Zombies is installed (Zombies loads its vampire
  code from `/mods/Zombies` only).
- If Zombies' rising code errors, the hit is dealt as usual. Zombies' fallback calls `Log`, which does not exist, so
  that hit was lost.

## Checked, not changed

Zombies' rising reads `self.totalDamageTaken`, a field FAF no longer has. The game's Lua orders values of different
types by their type (GPG's change, which FAF and FA Remastered share), so `nil > 0` is false, not an error: the rising
works, and the kill's veterancy is given when the zombie dies for good, split by the damage over both lives.

## Games and replays

The fix changes the game, so it is a mod of its own, recorded in each game's mod list like any other. Replays of games
played without it play without it. The interface adds it to new games where Zombies is enabled.

`test_zombies.lua` is a check for `moho64 --sim-lua` (its first lines give the command); the game does not load it.
Before and after (fa_speedtest, no lobby options, as a game whose lobby never offered them):

| Check | Zombies alone | With this fix |
|---|---|---|
| Set up after 10 ticks; a hit of 50 | no; 300 -> 300 | yes; 300 -> 250 |
| Killing blow on a zombie-army unit not yet a zombie | rises at full health | rises at full health |
| Zombie-army unit finishes building | plain unit | zombie |
| Zombie commander's decay loop | starts | returns at once |
| Zombie slot 99 (no such player); a hit of 50 | units wait all game; 300 -> 300 | wait ends; 300 -> 250 |
