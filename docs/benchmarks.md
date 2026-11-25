# The engine's measurements (benchmarks)

Draft (2026-10-20). These are the simulation's numbers for docs/performance-lessons.md section 3. They give later
performance work its "before" (ground rule 2: commit, hardware, scenario, numbers). This is measuring only:
nothing here was optimised. Newest first.

**Machine (all rows):** AMD Ryzen 9 9950X3D (16 cores, 32 threads), 94 GB RAM, Windows 11 Pro (build 26300).
The engine is built by `tools/build_zig.py` (`-O2 -ffp-contract=off -fno-fast-math`). The machine was **shared**
in every run: the other lab sessions and helpers had their own engine, viewer and interface programs running.
Each run's row says how busy the machine was. The numbers are good for comparing with each other and for seeing
where the time goes. Absolute speeds wait for a run on a quiet machine.

## How the numbers are taken

### The instrument: `MOHO64_PROFILE=1`

The code is in `src/core/profile.h` / `.cpp` and the phase timer in `src/sim/sim.cpp`. It is off unless the
variable is set. It only reads the clock and reads nothing of the simulation. With it on and off, the gate's
recordings are the same bytes (the check is below). At the end of a run it prints to stderr:

- **The tick's time:** the mean, p50, p95 and p99, the longest tick, ticks per second, and the game-speed multiple
  (ticks per second / 10, since normal speed is ten beats a second).
- **The Lua share:** the time inside the Lua VM. It is measured at the Lua API's two entry points (`lua_pcall`,
  `lua_resume`): small hooks in `third_party/lua`, NULL unless the profile is on. Only the outermost call of the
  sim's Lua state (and its threads) on the thread running the beats is timed; every other state's Lua (moho64ui's
  interface) is summed apart and printed as `profile: interface Lua <s> s` (docs/profiling.md, section 3).
  - Lua's own nested calls (pcall, `coroutine.resume`, a binding that calls back into Lua) count inside their
    caller.
  - The C++ work of a binding called from a script counts as Lua: it is the script's cost.
  - Everything else counts as the engine's (C++).
- **Per phase of the tick** (in Sim::Tick's order): its time, its share of the tick, and how much of it is Lua.
- **Per source of the Lua time:**
  - script threads, by the file their function comes from:
    - AI: `/ai/` paths, `aibrain`, `platoon`; M28's threads count here;
    - unit: unit, weapon, projectile and effect scripts;
    - other: everything else;
  - the engine's callbacks (`Sim::CallMethod`), by the object they are called on: unit, projectile, weapon, brain,
    another entity, or another object;
  - the command stream's Lua: `LuaSimCallback` (the callbacks from the interface to the sim) and
    `ExecuteLuaInSim`;
  - every other `lua_pcall` of the engine.
- **The peak working set:** the most memory the process held (Windows; on Linux the peak resident size).

Every 1000 ticks the log also gets each phase's ms per tick and its Lua part (`moho64 profile tick N ...`), so a
long game shows how the cost grows. `MOHO64_STATS=1` (it only reads) adds the unit count every game minute.

The phases, in the tick's order:

| Phase | What runs in it |
|---|---|
| economy | the path tables' background build, the economy's beat start, the threat map |
| navigators+paths | the navigators and their path searches (`LandNavTickAll`) |
| steering | the steering stage (spline points, predicted collisions) |
| weapons | the weapons: targeting, firing |
| commands | the command stage: every unit's command tasks (moves, builds, attacks, ...) |
| threads | the Lua threads stage: the script threads that are due |
| entitypass | the entity stage: each unit's motion and aim, collisions, beams, props with a motor |
| anim | the animations |
| projectiles | the projectiles' flight and impacts |
| recon | the recon beat (one army's blips per beat, `ReconBeat`) |
| formations | the formation update |
| killcleanup | the kill clean-up |
| advancecoords | the beat's coordinates committed: entity grid cells, props, intel circles |
| destroy+sync | the destroy queue, the focus army, the beat's sync |

Until this instrument, "recon", "formations", "killcleanup" and "advancecoords" were one lap, "recon+cleanup",
which was 20% of MP1's tick. In MP1 nearly all of it is the recon beat (below).

**The instrument changes nothing (checked 2026-10-19, main 652823a + the instrument).** The 13 gate replays and
MP2 and MP3 ran with the profile on and off: all 15 recordings were the same bytes, and all 15 passed the gate.
B1's session (M28, the engine's script fixes on) ran 6000 ticks on and off: the per-beat fingerprint and the
recording were the same bytes. Recordings from two different builds always differ, because they hold the random
draws' caller addresses, so an on/off comparison must use one exe.

**What the instrument costs:** less than the runs' own spread. B2's on runs were 2-12% slower than its off runs.
MP1's and B1's on runs were not slower at all (B1's off run had the busier machine).

### The runs

All runs are headless, started from the lab folder, with one exe for every row (main 652823a + the instrument).
Each benchmark runs twice:

- **profile off:** its ms per tick comes from the engine's own `moho64: timing:` line, so the instrument's cost is
  not in it;
- **profile on:** this run gives the distribution and the breakdown.

The runner (`run_bench.py`, kept with the configurations):

- **Pinning:** it pins the run to logical processors 0-15, the first CCD (the one with the extra cache; this is
  inferred from the speed). B2 for 6000 ticks ran 1.50-1.53 ms per tick there in three runs, and 1.69-2.01 on
  processors 16-31.
- **The lead's runs:** it waits while the engine lead's gate or full runs go. If they start during a run, it
  throws that run away and makes it again.
- **Load samples:** every 5 s it records how busy the machine is and how many other engine programs are running.

The benchmarks:

- **B1:** a four-AI game on Seton's Clutch (SCMP_009), 60 game minutes.
  - Run: `moho64 --init offline/bin/init_lab.lua --session b1_setons_4xm28.lua --seed 12345 --ticks 36000`.
  - Four M28 Adaptive AIs (key `m28ai`, not the cheating AIx). The lab already runs M28, so these are M28, not the
    stock AIs.
  - 2v2 on the map's two sides: start spots 1 + 3 against 2 + 4, one army of each faction.
  - Only the M28 mod; the lab's lobby options with cheats off, fog of war "explored" and victory "sandbox", so
    every run plays its full length.
- **B2:** a 1v1 of M28 Adaptive on Winter Duel (SCMP_013, 256 x 256, the stock two-player map), UEF against Cybran,
  30 game minutes.
  - Run: the same command with `--session b2_winterduel_1v1_m28.lua --ticks 18000`.
- **MP1 (from real play):** the 4v4 on Seton's that the gate uses, run to its end.
  - Run: `--sim replays/mp1_4v4_scmp009_20261016.SCFAReplay --ticks 20000`.

**Where the files would go:** `make_configs.py` writes the session files from the options of the lab's
`config_m28.lua`, with no human army. These files, `run_bench.py` and `summarize.py` would go into the repository
(for example `tools/bench/`) when this draft does.

**Two things to know:**

- A played session runs with the engine's script fixes, which the runner finds as `data/fixes` beside the exe or
  one folder up. Without them the log warns and the game's scripts run unfixed.
- M28 logs four script errors at the start: `IsM28AIPersonality` fails on the two civilian armies, which have no AI
  personality. The errors are M28's, and M28 carries on.

## H1: the heavy modded replay (2026-11-24, 4ca72048, exe built 2026-11-09 06:12)

The game the six late-game improvements are measured on: the owner's 2026-11-09 game on Seton's Clutch (SCMP_009),
the owner and seven M28 AIx armies, 20 mods (Total Mayhem, BlackOps, TvG veterancy, AI-Uveso, our M28 variant and
fix mods, and more). It was played in moho64ui under Lag Watch (session `2026-11-09_10-54-21`): 46,274 beats,
69.5 ms of sim per beat on average, 4,395 units at tick 46200.

- **The replay:** a copy of that game's `LastGame.SCFAReplay` (361,438 bytes) at
  `%LOCALAPPDATA%\FA Remastered\lagwatch\replays\2026-11-09_heavy.SCFAReplay`.
- **The mods:** `tools/bench/uids_heavy.txt`, the 20 uids in the replay's own order (another order makes moho64 warn
  that the session's mods differ from the mounted ones).
- **The late window:** tick 36000 to the end.

**The runner:** `python tools/bench/heavy.py run NAME [--ticks N] [--env K=V]... [--mods-file FILE] [--no-profile]
[--force]` writes `%LOCALAPPDATA%\FA Remastered\lagwatch\bench\NAME\` (game.log, stderr.txt, run.fp, luatotal.txt,
init.lua, result.json). It launches, from the repository folder:

    build-zig\moho64.exe --init <NAME>\init.lua --mods tools\bench\uids_heavy.txt --our-mods mods
        --sim <the replay> --log <NAME>\game.log --ticks <N, or 1000000000: the whole replay>

(moho64's own `--ticks` default is 0 beats; it stops at the end of the replay's command stream.) A folder holding a
finished run (result.json with ticks > 0) is kept unless `--force`. The live log and the commit are read before the
launch, so a missing one fails at once. moho64 is stopped when run.fp has not grown for 15 minutes (before the first
beat too) or on Ctrl+C. result.json then still gets written, with an `error`, and the exit status is 1, as for a run
of 0 ticks or a non-zero `exit_code`.

with `MOHO64_THREADS=16 MOHO64_FIXES=1 MOHO64_STATS=1 MOHO64_FINGERPRINT=<NAME>\run.fp`, and unless `--no-profile`
`MOHO64_PROFILE=1 MOHO64_PROFILE_HITCH=100 MOHO64_PROFILE_LUATOTAL=<NAME>\luatotal.txt`. Every other `MOHO64_`
variable of the caller's environment is dropped.

- **init.lua** is `speedtest/init_speedtest_faf.lua` (FAF's init, the owner's vault mods) and then the repository's
  `mods/` folders mounted at `/mods/<folder>`, as moho64ui mounts them. moho64 mounts `--our-mods` only for
  `--session`, not for a `--sim` replay: without these mounts the M28 variant is missing, its sim callback is
  unknown ("No callback named: M28SharedArmiesCallback") and the game has 14 units at tick 600 where the live one
  had 47.
- **result.json:** `ticks`, `sim_seconds`, `ms_per_tick` from moho64's `moho64: timing:` line; `late_ms_per_tick`,
  the runner's wall clock from the first stats tick (every 600th) at or after 36000 to the last one, per tick
  between; `diverged_at`, the first `moho64 stats tick N: units U` whose U is more than 2% off the live log's
  (null: none); `exe_commit`, HEAD and the exe's build time (moho64.exe records no commit of its own).
- **The wall clock is read from run.fp, not from the log.** The log goes through a 4 KB buffer: a quiet run writes
  ~1.2 KB per 600 ticks, so its stats lines reach the disk in clumps ~2000 ticks apart. A fingerprint line is ~570
  bytes, so run.fp reaches the disk every ~7 ticks.
- `heavy.py compare A B` runs `tools/twocopies.py --compare` on the two runs' run.fp (the beats both have): exit 0
  and "identical N beats", or exit 1 and the first differing beat.
- `heavy.py table NAME` reads the run's luatotal.txt: the top 20 functions by self time, the self time per owner
  (M28, TvG, BlackOps, Total Mayhem, other mods, FAF base, by the function's path) and TvG's `XPOverTime` in ms per
  beat, over the whole run and over ticks 36000 to the end (from `luatotal.36000.txt`, the copy `run` keeps of the
  totals file as dumped at beat 36000). A mod's hooks are joined to the file they hook into one chunk named by that
  file (`LoadScriptWithHooks`), so their functions are listed under that file's path at the lines after it: the
  table places them by the run's "Hooked X with Y" log lines and the files' lengths (the base file from FAF's
  gamedata archive, the hooks from `mods/` or the vault), and a hooked file whose parts it cannot all read stays FAF
  base. `XPOverTime` is a thread's function, listed as `? ...\lua\sim\unit.lua:<line>`; the table finds it by its
  line in TvG's hook.

**Smoke run** (`run smoke --ticks 3000`, profile on): 3,000 ticks, 50.26 s, 16.75 ms/tick, `diverged_at` null (units
47 / 152 / 275 / 454 / 683 at ticks 600-3000, as live); 83 s in all with ~25 s of start-up; run.fp 3,003 lines. A
second run of the same 3,000 ticks: `compare` says identical 3,001 beats.

| Run | Ticks | ms/tick (all) | late ms/tick | diverged_at |
|---|---|---|---|---|
| base-a (`--no-profile`) | 46,303 | 76.62 | 90.74 | null |
| base-b (`--no-profile`) | 46,303 | 64.98 | 86.18 | null |

- **compare base-a base-b:** identical 46,498 beats. The whole replay reproduces beat for beat, and neither run
  departs from the live game's unit counts (`diverged_at` null up to the live log's last stats tick, 46,200).
- **Noise** (the difference of the two late ms/tick, the bar every later change has to clear): 4.56 ms/tick, 5%.
  Over all ticks the two runs differ by 11.64 ms/tick (16%): base-a ran while other work used the machine (agents,
  an editor), so use the late window and base-b as the cleaner figure. A timing gain under about 5 ms/tick late is
  not shown by one run; repeat it.

**The full profile** (`run profile-1`, profile on, exe of `5d1ad61a`): 46,303 ticks, 69.28 ms/tick, late 92.54 ms/tick,
`diverged_at` null, identical to base-b over 46,498 beats (the timer does not change the game). Scripts take 19.5 ms
of each beat on average; M28 is 87% of that. TvG's `XPOverTime` costs 0.55 ms/beat over the run and 0.60 late, under
the 3 ms bar, so the XP ticker throttle (part 3b) is not built.

```
heavy table profile-1: mode time; samples 21674944, sampled 900.7 s of Lua; 46303 ticks (ms/beat over those)

Top 20 functions by self time:
     self ms  ms/beat   total ms  owner         function
     48574.2    1.049    48574.2  M28           GetExperimentalsBeingBuiltInThisAndOtherLandZones ...\fa-remaster\mods\m28-variant\lua\ai\m28engineer.lua:12032
     38989.3    0.842    41715.8  M28           GetCombatThreatRating ...\fa-remaster\mods\m28-variant\lua\ai\m28unitinfo.lua:748
     35212.9    0.760    86471.6  M28           SendUnitsForRefueling ...jects\fa-remaster\mods\m28-variant\lua\ai\m28air.lua:3215
     34057.3    0.736    34381.9  M28           GetAirThreatLevel ...\fa-remaster\mods\m28-variant\lua\ai\m28unitinfo.lua:1510
     24872.2    0.537    24913.2  M28           UpdateForAdjacentLandZone ...ects\fa-remaster\mods\m28-variant\lua\ai\m28land.lua:1656
     22996.6    0.497    48066.6  M28           RecordClosestAdjacentEnemiesAndGetBestEnemyRange ...ects\fa-remaster\mods\m28-variant\lua\ai\m28land.lua:1617
     22822.4    0.493    39686.4  M28           UpdateRecordedOrders ...ts\fa-remaster\mods\m28-variant\lua\ai\m28orders.lua:185
     20026.8    0.433   376881.6  M28           ? ...ects\fa-remaster\mods\m28-variant\lua\ai\m28land.lua:11871
     19841.0    0.429    24708.2  M28           GetBlueprintThatCanBuildOfCategory ...s\fa-remaster\mods\m28-variant\lua\ai\m28factory.lua:74
     19599.7    0.423    54810.6  M28           ConsiderActionToAssign ...\fa-remaster\mods\m28-variant\lua\ai\m28engineer.lua:10382
     17567.8    0.379    50813.8  M28           UpdateUnitPositionsAndLandZone ...ects\fa-remaster\mods\m28-variant\lua\ai\m28land.lua:295
     17456.3    0.377    85345.6  M28           ConsiderMinorLandZoneEngineerAssignment ...\fa-remaster\mods\m28-variant\lua\ai\m28engineer.lua:17237
     17287.8    0.373    17287.8  M28           GetUnitAirStagingSize ...jects\fa-remaster\mods\m28-variant\lua\ai\m28air.lua:3205
     16887.3    0.365    16887.3  FAF base      GetCommandQueue ...gramdata\faforever\gamedata\lua.nx2\lua\sim\unit.lua:5087
     15853.5    0.342    15853.5  M28           RecordClosestAdjacentRangesAndEnemies ...ects\fa-remaster\mods\m28-variant\lua\ai\m28navy.lua:2516
     13852.7    0.299    30614.9  M28           FilterToAvailableEngineersByTech ...\fa-remaster\mods\m28-variant\lua\ai\m28engineer.lua:4884
     13541.9    0.292    14598.9  M28           ManageWaterZoneScouts ...ects\fa-remaster\mods\m28-variant\lua\ai\m28navy.lua:7033
     13143.4    0.284    17765.7  M28           UpdateUnitLastKnownPosition ...ects\fa-remaster\mods\m28-variant\lua\ai\m28team.lua:1344
     13013.2    0.281    15504.5  M28           GetAvailableLowFuelAndInUseAirUnits ...jects\fa-remaster\mods\m28-variant\lua\ai\m28air.lua:874
     12865.7    0.278    49252.5  M28           RecordGroundThreatForLandZone ...ects\fa-remaster\mods\m28-variant\lua\ai\m28land.lua:447

Per owner (self time, which adds up to the sampled Lua):
  owner           self s  share  ms/beat
  M28             783.71  87.0%   16.926
  TvG              26.13   2.9%    0.564
  BlackOps          0.15   0.0%    0.003
  Total Mayhem      0.03   0.0%    0.001
  other mods       14.39   1.6%    0.311
  FAF base         76.31   8.5%    1.648
  all             900.72 100.0%   19.453
  (a mod's hooks are listed under the file they hook, at the lines after it: 45 hooked files placed by the run's "Hooked" log lines; the functions of any other count by their path)

TvG XPOverTime:
  (? ...gramdata\faforever\gamedata\lua.nx2\lua\sim\unit.lua:5736)
  whole run:   self 0.030 ms/beat, total 0.554 ms/beat (1379.1 / 25664.5 ms over 46303 ticks)
  late window: self 0.031 ms/beat, total 0.599 ms/beat (ticks 36000-46303: 322.5 / 6172.1 ms; luatotal.36000.txt minus the end)
```

**The exact speedups** (`run b117`, `--no-profile`, exe of `7bff3664`: `-mcpu=x86_64_v2` plus upstream's batch 117):
46,303 ticks, 66.41 ms/tick, late 87.83 ms/tick, `diverged_at` null, identical to base-b over 46,498 beats. Against the
baselines (late 86.18 and 90.74, noise 4.56) that is no measurable change here; both stay in because they are exact
and upstream's. Each was also proven alone on the first 12,000 ticks (`v2-short` = base, `b117-short` = `v2-short`,
12,001 beats each), the speedtest fingerprint is unchanged, and the collector's own check
(`MOHO64_GC_VERIFYORDER=1 MOHO64_GC_VERIFYLOG=1`, 12,000 ticks) verified 5,753,229 rescans with no failure. One full
run covers both changes; a full run of the flag alone was not made.

The same run's stats lines give the first honest heap figure: `lua heap true` is 10.7 GB at tick 36,000 and 10.1 GB
at 46,200 (the old 32-bit figure read 2.3 GB and 1.7 GB), with 55.2 M and 49.8 M collector objects.

**The TvG veterancy fix** (`run tvgfix2`, `--no-profile`, exe of `10c4bfcd`, the fix mod appended to the replay's own
mod list with `--extra-mods-file`): the `field 'xp'` and `field 'XpModfier'` errors go from 2,552 to 0, and all
"attempt to" script errors from 2,655 to 210 (what is left is other mods: 143 `Destroy`, 36 `NotifyOfDroneDeath`, 26
arithmetic on a boolean). The game is the same as `b117` for 18,294 beats and differs from tick 18,294 on, as
intended: from there the hits that used to die in the error land. Because it is a different game after that, its
times (65.74 ms/tick, late 79.91; Lua heap 3.3 GB at tick 36,000) are not a speed comparison with `b117`. A first
run, `tvgfix`, passed the fix through `--mods-file` and was identical to `b117` with every error still there: in
replay playback the replay header's mod list wins over `--mods`.

**The collector's catch-up cap and hurried script collects, on by default** (`run head-final`, `--no-profile`, exe of
`3e66904d`, no switch set; deviations.md 14): 46,303 ticks, 66.15 ms/tick, late 89.59 ms/tick, identical to `b117`
over 46,498 beats, so this is the branch head's full-length proof as well. Against `b117`:

| | `b117` | `head-final` |
|---|---|---|
| collector objects, most at a stats line | 66.1 M | 50.7 M |
| `lua heap true` at tick 46,200 / most | 10.1 / 12.9 GB | 5.4 / 10.0 GB |
| longest beat-end collector step | 90 ms | 151 ms |
| beats with a step over 10 / 20 / 50 ms | 10,233 / 10 / 1 | 6,736 / 20 / 8 |
| mean beat-end step | 3.58 ms | 3.69 ms |
| cycles finished at once, ceiling raises | 0, - | 0, 0 |

- The heap is about half and the time is inside the baselines' noise (late 86.18 to 90.74).
- The cap costs a few longer steps here (8 beats over 50 ms against 1). Headless, this replay never reaches the
  ceiling either way, so the freeze the cap is for (2.9 s in the live game) is not in these numbers; it was
  reproduced only with a lowered `MOHO64_GC_CEILING` (302 and 444 ms without the cap, none with it).
- `MOHO64_GC_BEHINDCAP=0 MOHO64_GC_SCRIPTFULL=now` gives `b117`'s collector back.

**2c kept: mimalloc's new and delete in `moho64ui.exe` too** (2026-11-25, runs in `lagwatch\mi5-*`). Five windowed
Lag Watch runs of this replay to tick 12,000, in the order A, B, mimalloc 1, mimalloc 2, C. Figures are sim beat ms and
picture-update ms per beat (the game.log `beat N on its thread` line, averaged over beats 6000-12000), then frame-to-frame
p95 ms (summary.md, whole run):

| run | sim beat ms | picture ms/beat | frame p95 ms | peak working set MB |
|---|---|---|---|---|
| baseline A | 40.67 | 9.36 | 52.40 | 13,923 |
| baseline B | 40.87 | 9.38 | 53.33 | 14,288 |
| baseline C | 39.43 | 9.01 | 50.96 | 14,365 |
| mimalloc 1 | 41.20 | 8.35 | 45.93 | 14,196 |
| mimalloc 2 | 40.53 | 7.99 | 46.06 | 14,240 |

- Both mimalloc runs beat every baseline on frame p95 by at least 4.9 ms, and on the picture update.
- Their sim beat time is +0.88 and +0.21 ms against the baselines' mean of 40.32. Mimalloc 1 is 0.33 ms above the
  slowest baseline (B), within the 1.0 ms allowance.
- Statistical limits: two runs per arm; frame p95 is over the whole run, loading and exit included; the runs were not
  interleaved (A, B, M1, M2, C), and the last run was the fastest baseline, so there is run-order drift.
- Peak working set (psutil `peak_wset`) is unchanged.
- All five runs are identical to `b117-short` over 12,001 beats.
- The `--mi-debug` build played a skirmish for 3,102 ticks and this replay to tick 6,000 (identical 6,008 beats), with
  exit 0 and no mimalloc message. In the skirmish its map open took 557 s at the map's "water, decals, mist" step:
  slow, not a hang.
- Save and load were not tried: the engine cannot save yet.

**Picture copy (Part 5), sub-timers** (2026-11-25, `lagwatch\pic8-base`, mimalloc build, windowed Lag Watch run to tick
40,000 with `MOHO64UI_PICTURE_TIMES=1` and `MOHO64UI_PICTURE_FP`). Means in ms per beat of `SimFrames::Beat`'s parts:

| beats | views | poses | hidden | units | projectiles | entities | props+effects | sum | beat-line picture | sim |
|---|---|---|---|---|---|---|---|---|---|---|
| 6000-12000 | 1.90 | 1.69 | 0.20 | 1.00 | 0.25 | 0.47 | 2.55 | 8.07 | 9.63 | 41.40 |
| 34000-40000 (late) | 3.99 | 3.21 | 0.40 | 1.70 | 0.29 | 0.48 | 1.22 | 11.30 | 13.19 | 82.54 |

- `MOHO64UI_PICTURE_TIMES=1` logs the parts line for every beat, not only for hitch beats as the plan said: the window
  means need every beat (a stated deviation).
- The beat line's picture time includes the picture fingerprint's hashing and AskBuildable, which no part counts.
- The two largest parts, `UnitViews` and `UnitPoses`, come to 7.20 ms late: under the 8 ms bar, so the parallel loops
  (step 3 of Part 5) cannot gain 5 ms and are not built. Sim fingerprint: identical to `b117` for 40,003 beats.
- One `UnitViews` per beat (`lagwatch\pic8-views`, same replay to tick 12,000): the beat's sounds and the interface's
  units now read the picture's views of the beat. Picture fingerprint identical to `pic8-base` for 12,012 beats, sim
  fingerprint identical to `b117-short` for 12,001 beats; both callers took the shared views every time (units 12,000
  of 12,000, sounds 11,000 of 11,000 at the last count line). Beats 6000-12000: picture 9.23 ms (was 9.63: within
  the 1 ms noise line, as expected, since the picture's own work is unchanged), views part 1.92 (1.90), sim 41.20.
- The saving is not measured. It is estimated from Beat's own views part: about 1.9 ms per caller per beat at beats
  6000-12000 and about 4 ms late. No timer covers either caller (`DecideBeatSounds`' `workerSoundSeconds_` is not
  logged, and `DeliverSync`/`RefreshUserUnits` have none), so neither caller's time was measured before or after. The
  late window (34000-40000) was not rerun after this change.
- An identical picture fingerprint does not exercise this change: Beat's output is the same with or without it. That
  the callers get the right views rests on the "shared N own 0" counters and on reading the code (the views are
  `sim`'s at its tick now, checked under the frames' lock, and the readers run with no beat running).

**Speedtest fingerprint:** `bench\speedtest-base.fp` (in the same lagwatch folder), 1,507 beats. The speed test's
battle (`speedtest/mount/maps/fa_speedtest/config.lua` as it stands: 4,000 units, 1,500 ticks, so the game ends at
beat 1,506) with run_speedtest.py's default moho settings (`MOHO64_FIXES=0`, `MOHO64_THREADS=1`). There is no
session table for it (run_speedtest.py starts it with `/map`), so it ran through a marks file:
`twocopies.py --marks <file> --ticks 6000 --out bench\speedtest-base`, the file's run line
`cd /d <repo> && set "MOHO64_FIXES=0" && set "MOHO64_THREADS=1" && build-zig\moho64.exe --init
<repo>/speedtest/init_speedtest_faf.lua /map /maps/fa_speedtest/fa_speedtest_scenario.lua /diff 2 --seed 1 --ticks
6000`. The two copies: identical 1,507 beats.

## B3 and B8: first baselines (draft, 2026-10-21, main 533e7cc + the order-latency log)

Measured on main 533e7cc in my worktree wt39, with two test-only additions (`fix_profile_order_latency_on_533e7cc.patch`,
neutral when off):
- the `--orders` verb `issuegroup`: one order to every unit of an army, through the command stream, as a player's
  selection would give it;
- `Sim::ProfileTrackOrder`, the per-unit "first beat with a path / first beat moving" log under MOHO64_PROFILE.

The runs:
- headless, on the Ryzen 9 9950X3D, which was shared with the other sessions, not pinned;
- MOHO64_PROFILE on, MOHO64_FINGERPRINT on with a name per run;
- the machine's free memory checked every 2 s, with the run stopped under 26 GB. None came near that: the lowest
  free was 48.9 GB.

**The set-up.**
- **Map: Hanna Oasis (SCMP_028).** Seton's land is too small for 16,000 units: it is two islands of about
  400 x 400. Hanna Oasis is 40 km of mostly open land with a lake in the middle.
- **Session `b3_session_hanna.lua`** (made by `make_session.py`): two armies with no AI, both "human" with owners 0
  and 1 (army 1 takes the `--orders` commands); UEF against Cybran; no mods; cheats off; fog of war "explored";
  victory "sandbox".
- **The units** come from `--orders` files made by `make_orders.py`: CreateUnitHPR before beat 1, in rows 2.5
  apart.

### B3: mixed land armies ordered at each other (`b3_<total>.txt`)

- **Units:** total/2 per army across x 300..1700. Army 1 starts from z 290 and goes back; army 2 from z 470 and goes
  back. The two fronts are 180 apart.
- **Mix, per 20:** T1 tank x7, T2 tank x5, T1 artillery x2, T1 AA x2, T2 missile launcher x2, T3 bot x1, scout x1.
- **Orders:** before beat 5, each army gets one sim-Lua `IssueAggressiveMove` to the other's block.
- **Length:** 700 beats, with `--seed 1`.

| Units | ms per beat: mean / p50 / p95 / p99 / longest | Game speed | Lua share | Peak memory | Units alive at beat 600 |
|---|---|---|---|---|---|
| 2,000 | 35.5 / 35.5 / 49.8 / 70.4 / 166 | 2.8x | 17.8% | 1.0 GB | 1,626 |
| 8,000 | 75.4 / 68.6 / 125.7 / 185.6 / 307 | 1.3x | 15.1% | 1.3 GB | 7,694 |
| 16,000 | 91.9 / 89.9 / 135.8 / 162.4 / 207 | 1.1x | 15.3% | 1.6 GB | 15,697 |

The tick by phase, the share of the 700 beats' time:

| Phase | 2,000 | 8,000 | 16,000 |
|---|---|---|---|
| navigators+paths | 49% | 43% | 40% |
| entitypass (motion, collisions) | 22% | 28% | 30% |
| weapons | 5% | 7% | 9% |
| threads (Lua) | 9% | 6% | 5% |
| steering | 5% | 5% | 5% |
| commands | 2% | 3% | 4% |
| recon, coordinates, destroy+sync | 4% | 5% | 6% |

Mean ms per beat by stretch of the run, with the largest phases:

| Beats | 2,000 | 8,000 | 16,000 |
|---|---|---|---|
| 1-100 | 23.7 (paths 15.2, entity 4.8) | 47.9 (paths 21.8, entity 14.2) | 53.3 (paths 19.0, entity 18.5) |
| 101-300 | 41.0 (paths 24.8, entity 8.5) | 83.8 (paths 42.0, entity 22.8) | 85.3 (paths 37.6, entity 25.8) |
| 301-500 | 40.4 (paths 16.9, entity 9.4) | 96.1 (paths 41.2, entity 26.3) | 121.3 (paths 52.0, entity 35.4) |
| 501-700 | 31.1 (paths 12.1, entity 7.2) | 60.2 (paths 19.1, entity 17.8) | 88.2 (paths 28.6, entity 26.6) |

**How to read it.**
- **The cost does not grow linearly with the units yet**, because in 700 beats most of them have not reached the
  fight: only about 300-380 units died in each case.
- **Paths:** the army's path queue gives out searches at a fixed rate per beat (B8 below: about 57 a beat). An
  army of 8,000 gets its last path some 140 beats after the order, and the crowd behind the fronts then waits for
  room to move.
- **What dominates:** path searches and the navigators, then the entity pass (motion and collisions).
- **Next run:** a run of about 3,000 beats would measure the armies fully engaged. At 16,000 it takes about 5
  minutes.

### B8: order latency (`b8_<n>_<type>.txt`)

- **Units:** n UEF T1 tanks (uel0201) of army 1 in a block 50 wide, 2.5 apart.
- **The order:** before beat 30, one order to all of them through the command stream (`issuegroup`), to a point
  150 away.
- **The log:** per unit, the first beat its navigator has a path (its search delivered, or a formation slot to
  follow) and the first beat it moved. Beat 1 is the first after the order. The ms are the beats' own compute,
  headless; in a game each beat is at least 100 ms.

| Selected | Every one has a path | Every one is moving | Per unit, the path's beat p50 / p95 / last | Per unit, the first move's beat p50 / p95 / last |
|---|---|---|---|---|
| 50 | beat 4 (31 ms) | beat 5 (34 ms) | 3 / 4 / 4 | 4 / 5 / 5 |
| 100 | beat 5 (32 ms) | beat 6 (36 ms) | 4 / 5 / 5 | 5 / 6 / 6 |
| 500 | beat 11 (139 ms) | beat 12 (158 ms) | 7 / 11 / 11 | 8 / 12 / 12 |
| 2,000 | beat 35 (1.44 s) | beat 262 (8.6 s) | 19 / 33 / 35 | 21 / 120 / 262 |

FormMove (type 4) gave the same beats as Move (type 2). The order carried no formation (`formIndex` -1), so it is a
plain move; a formation move needs the interface's formation index, which `issuegroup` does not give yet.

**In a game at normal speed** (100 ms a beat):
- 50 units are all moving after about 0.5 s, and 500 after about 1.2 s;
- 2,000 have all their paths after 3.5 s, but the last one moves only after about 26 s, because the block's rear
  waits for the front to clear;
- half of the 2,000 are moving after 2.1 s.

**What it says, measured** (the reasons are for the optimisation phase to confirm):
- The paths arrive at about 57 per beat. That rate is the army's path queue, which follows the original's order and
  budget, so changing it is a fidelity question for Chris.
- Past the paths, a big block's rear is held up by the units in front of it (crowding), not by compute. At 2,000
  units a beat cost about 41 ms here.

## B9: many factory upgrades starting in one beat (draft, 2026-10-21)

Chris, 2026-10-20 (via the renderer), on the lag at a UEF factory's T2 upgrade: "imagine in a game with 16 ai or
players all upgrading that is going to cause massive lag we have to make it near seamless and extremely fast." For
the optimisation phase this is a must.

**The scenario.**
- The renderer's set-up `_scratch/render/config_m28_setons_r.lua`: seven M28 AIx armies and one player on the
  rebuilt Seton's Clutch (SETONS_R), with Chris's mods. Run with `--seed 7 --maps visuals/maps`, headless.
- `--orders orders_<case>.txt`, written by `make_orders.py`:
  - at beat 100, CreateUnitHPR makes N T1 land factories (ueb0101) in a 4 x 4 grid, 14 apart, round 685, 365 (the
    renderer's `--upgrade-test` spot);
  - at beat 160, one Lua line orders all N to upgrade to ueb0201 (IssueClearCommands + IssueUpgrade). The line is
    repeated every other beat to beat 200 for any factory not yet upgrading, because the army's M28 may give its
    own orders;
  - a second wave of N, made at beat 300 round 685, 425, is ordered at beat 400. By then the T2's files and data
    are already read, so this wave measures the steady cost.
- **Cases:** N = 1, 4, 8, 16 for army 1; and 16 spread over the eight armies, 2 each.
- **The number:** the beat after the order (161 and 401), from `MOHO64_PROFILE=1 MOHO64_PROFILE_HITCH=10` (the
  beat's phases, its Lua by source, its longest calls, and engine sections). Without the orders, both beats take
  under 10 ms.

**Baseline (main 896c551 plus the hitch log, Ryzen 9 9950X3D shared, not pinned).** Each cell gives the first wave
then the second wave.

| Upgrades in the beat | The beat | Command stage | Lua threads stage |
|---|---|---|---|
| 0 | under 10 ms | - | - |
| 1 | 46.6 / 45.0 ms | 21.9 / 23.1 | 23.1 / 20.1 |
| 4 | 189.8 / 193.3 ms | 93.6 / 93.9 | 94.6 / 97.2 |
| 8 | 303.0 / 281.6 ms | 145.8 / 152.6 | 155.3 / 126.9 |
| 16, one army | 575.4 / 517.5 ms | 286.4 / 270.7 | 287.2 / 244.7 |
| 16, two each in eight armies | 523.8 / 284.3 ms | 277.7 / 183.3 | 244.2 / 99.0 |

It grows linearly: about 30-36 ms per upgrade (31 ms in a run with a quieter machine). Nearly all of it falls in
the one beat; the next beats are back to normal.

**Must-fix for the optimisation phase (2026-10-21).** The pre-step-2 baseline:
- the set-up: main 4363eb5, 16 upgrades in one army;
- the runner `par_bench.py` on a quiet machine (no other sim running), in mp2's scratch bench\par_baseline_4363eb5.
- **The upgrade beats:** beat 161 is **479 ms** and beat 401 is **413 ms** at n = 1. At n = 32 they are 463 / 405:
  nothing of this is parallel yet.
- **The whole run:** 15.5 ms a beat mean, p99 354 ms.
- **The target:** Chris's "near seamless" with 16 armies upgrading at once. The two halves above (FlattenSkirt's
  per-vertex `FlattenMapRect` through every path grid, and M28's buildable-location re-check) are where it goes.

**Where an upgrade's time goes** (4 upgrades, read from the hitch log, the call timer and the instruction sampler):

1. **Command stage, about half.** The upgrade task makes the T2 unit, and its OnCreate costs 13-18 ms:
   - The path: FAF `FactoryUnit.OnCreate` (factoryunit.lua:42) → `StructureUnit.OnCreate` (structureunit.lua:90) →
     `FlattenSkirt` (structureunit.lua:350) → terrainutils.lua:55, which flattens the skirt vertex by vertex: 81
     calls of the engine's `FlattenMapRect` per factory.
   - Each of those calls runs `Navigation::TerrainChanged` (src/sim/entities.cpp → src/sim/navigation.cpp:70). That
     function updates every path grid the game has built, one grid per footprint kind, 21 at the start and more
     later.
   - 324 calls for 4 factories took 57.7 ms: 14.4 ms per factory, about 0.18 ms per call. The heights,
     NoteHeightChange, AirTerrainChanged and the units' re-snap are 0.4 ms together.
   - This is C++, but the profile counts it as "Lua" because it runs inside the OnCreate script call.
   - The rest of the script work is under 1 ms: OnDestroy of the T1, the unit states, buffs, effects. The first T2
     of the game also loads its skeleton (2-2.7 ms) and its script file (under 0.5 ms).
2. **Lua threads stage, the other half: M28.** In the same beat, M28 runs one engineer thread per new structure:
   - `m28engineer.lua:611` → `CheckIfSegmentsStillBuildable` (m28engineer.lua:769), 15-17 ms per upgrade.
   - It re-checks about 16,700 build locations: `CanBuildAtLocation` (m28engineer.lua:424) about 16,750 times,
     `GetPositionFromPathingSegments` (697), `IsTableEmpty` (m28utilities.lua:293), M28's own profiler wrapper
     (m28profiler.lua:52, called although it is off), and the engine's `CanBuildStructureAt` about 16,780 times.
   - With the call timer on, the engine's `CanBuildStructureAt` was about a tenth of that thread's time. The rest is
     M28's own Lua.
   - This part is M28's, not the engine's. Across eight armies it was lower in the second wave: 99 ms for 16
     against 245 ms in one army.

**What else stands out in the same game** (the same tools, the first 600 beats):
- **Start-up beats** (Lua threads, M28's map set-up):
  - Beat 10, 1.0-1.5 s: FAF's NavMesh generator (navgenerator.lua, via navutils.lua:143 from m28map.lua:9246 in
    M28's brain set-up, m28events.lua:4104), 97% of that beat's samples.
  - Beats 16 and 17, 0.33-0.46 s: M28Map (m28map.lua:5135 / 8292 / 1917 / 2294) with NavUtils queries
    (navutils.lua:1038).
  - Beat 21, 0.78-0.97 s: M28Map (7263 / 6734 / 6791), NavUtils, and M28Engineer's buildable-location search with
    92,700 `CanBuildStructureAt` calls.
- **Lua collections:** a full collection took 96-195 ms (at beats 16 and 21 here). Lua 5.0's collector stops
  everything, and its pause grows with the heap.
- **New path grids:** the first unit of a new footprint kind builds a path grid for the whole map: 21-144 ms in the
  game (beats 49, 253, 382, 569), and 3.56 s for the 21 grids made before beat 1 (inside the 22.9 s start-up).

**What this benchmark needs to become part of the suite:**
- the hitch log in the engine (now a measuring patch, `measure_hitch_log.patch`, not on main);
- `make_orders.py` and its orders files in `tools/bench/`;
- a 16-army set-up for the "16 AIs" case: Seton's has 8 start spots, so either a 16-spot test map of our own, or 16
  factories in fewer armies as here;
- pinned runs, as the other benchmarks.

## 2026-10-19/20: first baselines (main 652823a + the instrument, one exe for every row)

B2 and MP1 ran on 2026-10-19 and B1 on 2026-10-20. B1's off and on runs played the same game: the unit counts of
all 60 minutes were identical, and they were identical to a first try stopped at minute 52.

The lead's oracle probe (the original game, 2026-10-20 15:56-16:02, not pinned) came after these runs: B1 off ran
15:28-15:42, B1 on 15:42-15:53 and the B2 rerun 15:53-15:54. No run of the engine lead's overlapped any row
except B2's first profile-off run. During the B1 runs the other helpers kept their runs few and on processors 16-31
as asked; the machine was still 52-67% busy.

| | B1 (4x M28, Seton's, 60 min) | B2 (1v1 M28, 30 min) | MP1 (4v4 players, to its end) |
|---|---|---|---|
| Ticks (game time) | 36,000 (60:00) | 18,000 (30:00) | 18,600 (31:00) |
| Units at the end (most) | 2,790 (2,792; 931 aircraft) | 346 (349) | 2,087 (2,087) |
| ms per tick, profile off | 22.16 (the machine 67% busy) | 2.61 / 2.68 / 2.71 | 6.02 / 6.93 (the second with the machine half busy) |
| ms per tick, profile on: mean | 18.66 (52% busy) | 2.77 / 2.93 | 5.86 / 5.87 |
| p50 / p95 / p99 | 16.5 / 38.2 / 56.9 | 2.30 / 5.80 / 13.1; 2.44 / 6.20 / 13.4 | 5.48 / 11.5 / 21.2; 5.48 / 11.5 / 22.1 |
| Longest tick | 2,269 ms (see below) | 203 / 216 ms | 237 / 263 ms |
| Ticks per second (game speed) | 53.6 (5.4x) | 361 / 341 (36x / 34x) | 171 / 170 (17x) |
| Lua share of the tick | 49.5% | 45.4% / 46.5% | 13.7% / 13.7% |
| Peak working set | 4.1 GB | 333 MB | 859 MB |
| Start-up (rules + session) | 3.4-3.9 s | 1.4-1.6 s | 3.6-4.1 s |
| Machine busy (mean) / other engine programs | 52-67% / 7.6-8.3 | 28-57% / 1.6-12 | 25-50% / 1.6-3.6 |

Each cell gives the runs in order: B2 has two off/on pairs plus a profile-off rerun, MP1 has two pairs. B2's first
profile-off run had the lead's gate start during it; the rerun (2.71), with the machine busier, agrees with it. B1's
off run is slower than its on run because the machine was busier then (the instrument costs less than that, see
above). During B1's off run the machine's free memory went down to 21.7 GB once, from the other programs: B1
itself holds 4.1 GB at most.

### Per phase (share of the tick; in brackets the Lua part of the phase)

| Phase | B1 | B1, ms per tick | B2 | MP1 | MP1, ms per tick |
|---|---|---|---|---|---|
| threads | 42.6% (99%) | 7.95 | 40.7% (99.5%) | 3.9% (94%) | 0.23 |
| navigators+paths | 21.0% (0%) | 3.92 | 35.1% (0%) | 30.8% (0%) | 1.80 |
| entitypass | 16.9% (18.5%) | 3.15 | 10.8% (15%) | 18.4% (8.5%) | 1.08 |
| recon | 5.8% (3%) | 1.08 | 3.0% (1%) | **22.0%** (0.6%) | 1.29 |
| commands | 5.6% (58%) | 1.04 | 4.0% (74%) | 15.0% (52%) | 0.88 |
| advancecoords | 2.4% | 0.44 | 1.0% | 2.8% | 0.16 |
| weapons | 2.3% (11%) | 0.43 | 1.0% (10%) | 1.5% (15%) | 0.09 |
| steering | 1.8% | 0.34 | 3.3% | 1.4% | 0.08 |
| destroy+sync | 0.6% | 0.11 | 0.2% | 0.5% | 0.03 |
| economy | 0.5% | 0.09 | 0.4% | 1.7% | 0.10 |
| formations | 0.4% | 0.08 | 0.3% | 1.8% | 0.11 |
| projectiles | 0.2% | 0.03 | 0.3% | 0.3% | 0.02 |
| killcleanup, anim | 0.0% | 0.00 | 0.0% | 0.0% | 0.00 |

In B2 and MP1 the two runs agree within one point in every phase.

### The Lua time by source

| Source | B1 | B2 | MP1 |
|---|---|---|---|
| threads-ai | 79.8% | 85.7% | 5.2% |
| threads-unit | 3.0% | 3.0% | 16.8% |
| threads-other | 2.7% | 0.5% | 4.8% |
| calls-unit | 11.9% | 9.2% | 61.2% |
| calls-projectile | 1.0% | 0.9% | 3.6% |
| calls-weapon | 0.6% | 0.3% | 2.9% |
| calls-brain / entity / other | 0.9% | 0.0% | 2.4% |
| sim-callbacks | 0.0% | 0.0% | 0.4% |
| engine (other `lua_pcall`) | 0.2% | 0.4% | 2.6% |

### How the cost grows (profile on)

B1, ms per tick over each ten game minutes (in brackets its Lua part), and the units at the end:

| Game minutes | 0-10 | 10-20 | 20-30 | 30-40 | 40-50 | 50-60 |
|---|---|---|---|---|---|---|
| ms per tick | 4.8 (3.4) | 12.2 (6.7) | 21.5 (10.7) | 25.5 (12.7) | 20.7 (9.6) | 27.3 (12.3) |
| Units | 705 | 1,237 | 1,839 | 1,917 | 2,539 | 2,790 |

B2 and MP1, ms per tick over each stretch of 2000 ticks (B2 from the repeat run, MP1 from the first), and the units
at its end:

| Ticks | B2 ms (Lua) | B2 units | MP1 ms (Lua) | MP1 units |
|---|---|---|---|---|
| 0-2000 | 1.0 (0.9) | 68 | 1.0 (0.4) | 255 |
| 2000-4000 | 1.9 (1.1) | 177 | 2.9 (0.9) | 704 |
| 4000-6000 | 3.0 (1.2) | 231 | 4.4 (0.9) | 1,247 |
| 6000-8000 | 2.7 (1.3) | 241 | 6.0 (1.1) | 1,431 |
| 8000-10000 | 2.3 (1.3) | 263 | 6.3 (0.8) | 1,709 |
| 10000-12000 | 2.8 (1.4) | 279 | 6.4 (0.7) | 1,836 |
| 12000-14000 | 3.3 (1.5) | 316 | 7.2 (0.7) | 1,938 |
| 14000-16000 | 4.2 (1.8) | 345 | 8.5 (0.8) | 2,066 |
| 16000-18000 | 5.2 (1.9) | 346 | 9.2 (0.8) | 2,087 |

**The B7 stand-in** (a late game of 30+ minutes and 1,500+ units, run for 3,000 ticks; until save / load exists):

- **B1's ticks 18,001-21,000** (minutes 30-35, 1,839-1,927 units): 28.0 ms per tick, 13.7 of it Lua (49%), 3.6x
  game speed.
- **MP1's last 3,000 ticks** (2,050-2,090 units): 8-10 ms per tick.

### What these first numbers say (measured; the reasons are for the optimisation phase to confirm)

- **AI games are half Lua.** Lua is 45-50% of the tick in B1 and B2, and 80-86% of that is M28's threads. Path
  searches come next (21% in B1, 35% in B2), then the entity pass (17% in B1). This is the shape
  performance-lessons 4.1 expected.
- **Real players cost far less Lua.** MP1 is only 14% Lua. Its tick goes to path searches (31%), the recon beat
  (22%), the entity pass (18%) and the command stage (15%, half of it Lua callbacks on units).
- **B1 ends at 2,790 units and averages 18.7 ms per tick over the hour.** From minute 20 on its ten-minute averages
  are 20.7-27.3 ms per tick (3.7-4.8x game speed), with single 1000-tick stretches up to 38.7 ms. MP1 at about
  2,000 units takes 8-10 ms. Of the gap, about two thirds is Lua: in the last stretches B1 spends 12.3 ms per
  tick in Lua against MP1's 0.8, and 15 ms in C++ against MP1's 8.4.
- **Comparing with the other rewrite:** their "4v4 AI on Seton's at ~4x real speed" is eight AIs. B1 has four and
  plays at 5.4x over the hour, 3.6-4x late in the game. An eight-AI run (the lab's `config_m28.lua` shape) would
  be the like-for-like comparison.
- **The old 20% "recon+cleanup" lap is the recon beat:** 22% of MP1's tick and almost no Lua. The formation update
  (1.8%), the kill clean-up (0%) and the coordinate commit (2.8%) are small. In the AI games recon is 3-6%.
- **The longest ticks:** 0.2-0.26 s in B2 and MP1, and 2.27 s in B1. B1's longest is very likely at the start:
  its first 1000 ticks average 4.2 ms against 2.2 ms for the next 1000, and a 6000-tick B1 run's longest was 1.4 s.
  This is inferred, not located: the summary keeps no tick number for the longest tick. M28's map analysis at the
  start is the likely cause. A tick number for the longest tick (and for the ten longest) would be a cheap
  addition to the instrument.
- **Memory:** 4.1 GB for B1, 0.86 GB for MP1, 0.33 GB for B2.

## B3 to B8: what each still needs (not built)

**What exists today:**

- headless played sessions (`--session`, `--seed`, `--ticks`);
- `--orders <file>`: per-tick lines `issue` (an order through the command stream), `lua` (one line of Lua run in
  the sim state), `callback` (a sim callback, by name only, without arguments), `pause` and `resume`;
- `MOHO64_START_LUA=<file>`: Lua run in the sim state right after the start;
- the sim's `CreateUnitHPR`, `IssueMove`, `IssueAggressiveMove` and `IssueAttack`;
- FAF's `CheatSpawnUnit` callback, which the interface's scenario S uses for its 2,000 tanks;
- the instrument above, the unit and projectile counts (`MOHO64_STATS`), and the fingerprint and recording for the
  same-results check.

Ours `CreateUnitHPR` does not check the unit cap (read in `src/sim/entities.cpp`). Spawned armies are not held back
by the cap; whether the original's is, is not read.

**What B3 to B6 need in common:**

- **A spawner.** A Lua file that, on tick 1, places N units of a fixed mix per army in a grid (positions, facing),
  plus a session file with two armies and no AI. It can run as `MOHO64_START_LUA` or as `--orders` lua lines today;
  only the script and its mix lists are missing.
- **Orders for thousands of units.** The sim's `IssueAggressiveMove` / `IssueAttack` from the same Lua reach every
  unit, but they skip the command stream. `--orders issue` takes at most 255 characters of unit ids (about 25
  units), so orders as a player gives them need a group form (an army, a category, an id range).
- **Counters the instrument lacks:** path searches per tick and cells expanded (performance-lessons 4.3), collision
  pairs tested, and the targets a weapon scans. The phases show where the time goes but not how much work it was.
- **Our own test map** (own maps only): a large flat land map for B3 to B5, and water for B6. Until then a stock map
  (Seton's at 20 km, The Great Void at 40 km, Betrayal Ocean for water) can stand in.
- **Memory:** what 16,000 to 64,000 units take is not known. The lab's memory rule (keep 24 GB free) applies to
  these runs.
- **The windowed variants:** the renderer's (FPS, GPU, draw calls, particles), on the same spawner.

**What each one needs beyond that:**

| | Scenario | Its own needs |
|---|---|---|
| B3 | 16,000 mixed land units ordered to attack each other | the spawner and the group orders; the path counters matter most here (searches, cells, the path queue's length) |
| B4 | 64,000 aircraft engaging | aircraft spawned in the air (`CreateUnitHPR` at height, layer Air); the per-army id space holds 2^20 serials, so the count is fine; the air grid and recon at this scale are unmeasured |
| B5 | 10,000 against 10,000 aircraft | two blocks with attack orders; the projectile count (in `MOHO64_STATS`) and the impacts per tick; particles are the renderer's |
| B6 | 2,000 ships | a water map; ships, submarines and torpedo users in the mix; the naval path and torpedo costs |
| B7 | a late game (30+ minutes, 1,500+ units) loaded from a save and run 3,000 ticks | **save / load** (not built; it comes after the known gaps and the classic AIs). Until then: B1's ticks 18,001-21,000 (1,840-1,930 units, 28.0 ms per tick), or MP1's last 3,000 ticks (2,050-2,090 units, 8-10 ms per tick). A cheap `MOHO64_PROFILE_FROM=<tick>` would cut such a window out of a long run without its start |
| B8 | order latency: select 50, 100, 500 or 2,000 units, give a move, measure ticks and ms until every unit has a path and moves | the units spawned; the move given as one order to N units through the command stream (the group form above); a log, for one command, of the first beat each of its units has a path and the first beat it moves, in beats and in wall ms from the beat the order was applied; the sizes in a script. The selection and the click are the interface's part (`docs/ui-benchmarks.md` scenario S stands in) |
