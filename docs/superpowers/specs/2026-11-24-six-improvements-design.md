# Six improvements for late-game speed and correctness: design

Date: 2026-11-24. Branch base: `remaster-fixes` @ `7ece7d2`. Status: draft for approval.

## Intent

The heavy game of 2026-11-09 (Seton's Clutch, 10 armies, M28 variant, 20 mods, about 4,400 units) ran at 0.74x over 77 game-minutes and 0.57x near the end. It had three freezes of about 2.9 s and 2,674 script errors, and the Othuy storm did little damage. A sweep of the logs, the engine code, the FAF scripts, the mods and upstream produced 202 ideas. A second pass tested the top ones against code and logs. This design covers the six the owner picked.

The six are ordered so that measurement comes first and every later step is proven against it.

## Goals

- Know where the sim's script time goes (46.6% of beat time has no breakdown today).
- Bank the speedups that keep game results identical: about 5-10% of beat time.
- Remove the TvG veterancy errors and make phason-beam hits land.
- Remove the multi-second collector freezes.
- Cut the per-beat picture copy, which is 20-22 ms late in the game.
- Make every gain provable on a real game through Lag Watch.

## Non-goals

- Moving the whole fork onto `upstream/main` (it changes results; planned after these six).
- Shortening the wait between beats (the earlier attempt caused click delay and missing highlights).
- Weapon-targeting balance, graphics presets, memory return, M28 behaviour changes.

## Anti-goals

- A change inside the engine that alters game results without being named and approved here. Only parts 3 and 4 may, and only as described.
- Any edit to the owner's mods folder, real settings, `speedtest/` or the Desktop shortcut.
- A speed claim that was not measured on the same replay or scene before and after.
- A regression in click response, selection highlights or build previews.

## Constraints

- The sim must reproduce the original's results beat for beat. The proof for an "exact" change is the repo's gate (`tools/regress.py`) plus fingerprint comparison of a replay before and after.
- No build while a game is open (the link step fails).
- Fix mods live in the repo's `mods/` folder and follow the `mods/build-range-x3-fix` pattern. They never edit the mod they fix.
- Commits use the GitHub no-reply address. Nothing is pushed without the owner's word.

## Evidence base

Logs: `%LOCALAPPDATA%\FA Remastered\lagwatch\2026-11-09_10-54-21\` (`game.log`, `stderr.txt`, `summary.md`, `system.csv`, `gpu.csv`).
Replay: `%LOCALAPPDATA%\FA Remastered\replays\Mentalize\LastGame.SCFAReplay` (361,438 bytes, dated Nov 9 12:43, still the heavy game as of 2026-11-24). The next game overwrites it. A safety copy exists only in a temporary folder, so step 1 copies it to a durable place before anything else.

Two cautions about that data:

- The logged game ran an older build (exe of Nov 9 08:53, with the since-removed early beat start). No long game has been logged on the current build.
- The replay was recorded before commit `af7c3f0`, so it may not play back identically on the current tree. Part 1 settles this.

## Approaches considered

**A. Measure first, then exact speedups, then the rest (chosen).** Fix the profiler, take a per-function profile, then apply changes one at a time and prove each. Slower to the first speed gain by one step, but every later step is aimed and measured.

**B. Move onto `upstream/main` first.** About 8-11% of beat time in one job with 4 small conflicts. Rejected for now: about 100 fidelity batches change results, old replays stop matching, and the baseline for every other measurement moves at the same moment.

**C. Go straight for the largest prize (the wait between beats).** Rejected for now: 0.74x to about 0.80x at best, medium to large effort, and it is the area that already produced a regression.

The owner picked A with six parts.

---

## Part 1. Profiler fix and a per-function profile of the heavy game

### Problem

Under `MOHO64_PROFILE`, the Lua timer adopts one owner thread, once per process (`src/core/profile.cpp:240-245`, `g_owner`). In `moho64ui` the Sim is built on the window thread (`ui/app/game_session.cpp:2031`, timer installed at `src/sim/sim.cpp:1031`) but beats run on the beat worker (`game_session.cpp:3998`, `4307`). `Enter`, `Exit` and the totals hook return early off the owner thread (`profile.cpp:56`, `69`, `164`). Result: the sim's script time is not counted (stderr: threads phase 1,498 s, Lua 1.87 s), and the interface's Lua is reported as the sim's.

Three related faults:

- `NextSource`/`NextLabel` (`src/sim/threads.cpp:316-317`) and `GcHook` (`profile.cpp:80-86`) have no thread check, and the interface's scheduler shares them. The collector's start time `g_gcT0` is a global that the interface's chained hook overwrites (`ui/user/user_state.cpp:42`, `111`). That is why the third freeze was not attributed.
- `DumpLuaTotals` on the beat thread reads `g_tot` while the interface thread may write it.
- Catch-up beats and `MOHO64UI_BEATS_HERE` run the tick on the window thread (`game_session.cpp:3247`, `4112`), so the owner is not fixed for a whole run.

Coroutine resumes are already timed and labelled (`third_party/lua/ldo.c:388-397`, `threads.cpp:154-200`). Nothing is needed there.

### Design

1. Make the profiler's state belong to a Lua state, not to the process. The sim's state and the interface's state each get their own counters, pending source and label, collector start time and totals table. Where a per-state struct is too invasive, the minimum is: `g_owner` becomes atomic and is re-adopted at the start of `Sim::Tick` (beside the thread-local block at `sim.cpp:2746-2754`), and `NextSource`, `NextLabel` and `GcHook` act only for the state that owns the profile.
2. The interface's Lua is reported under its own heading ("interface Lua"), never under the sim's.
3. `DumpLuaTotals` reads only the sim's table.
4. No change when `MOHO64_PROFILE` is unset.

### The profile run

1. Copy `LastGame.SCFAReplay` to a durable folder: `%LOCALAPPDATA%\FA Remastered\lagwatch\replays\2026-11-09_heavy.SCFAReplay`. This is a copy; the original is left alone.
2. Build the headless `moho64.exe` from the current tree (`tools/build_zig.py`).
3. Play the replay headless with `MOHO64_PROFILE=1`, `MOHO64_PROFILE_LUATOTAL=<file>`, `MOHO64_STATS=1`. Headless ticks beats on one thread, so the timer works even before the fix. Set `MOHO64_THREADS=16` so the worker pool matches the windowed game (headless defaults to 1, `src/core/workers.h:4`); script time is serial either way, but phase shares are not (author's call). Mods must be mounted as in the game; headless `--sim` does not read mod uids from the replay header, so the run passes them with the existing `--mods uids.txt` and `--our-mods` flags (`src/app/main.cpp:4`): the game's 20 mods plus the fork's three (`build-range-x3-fix`, `ultra-shields-fix`, `m28-variant`).
4. Check the playback is the same game: compare per-minute stats lines (units, created, projectiles) with the live log. If it diverges, the profile is still usable for shares up to the divergence point, and the report says where it diverged.
5. Output: a short table of self and total time by script function, grouped by owner (M28, TvG, FAF base, BlackOps, Total Mayhem, other).

### Acceptance

- A windowed Lag Watch game with the fix shows a sim Lua figure within 10% of the threads phase plus the script parts of other phases, and a non-empty totals file.
- The gate passes with profiling on and off; fingerprints are unchanged.
- The profile table exists and names the top 20 functions of the threads phase.

### Results

Unchanged. The hooks only read clocks.

---

## Part 2. Exact engine speedups from upstream

Three independent changes, each its own commit, each measured alone.

### 2a. Build for x86-64-v2

Add `-mcpu=x86_64_v2` to `common` in `tools/build_zig.py:53` and `ui/build_ui.py:59`, as upstream has it (`2f358a5b`, and the engine's own build since 2026-11-09). `-ffp-contract=off` stays; v2 has no FMA. Upstream measured about 2.7% of beat time on one 4v4 replay and found results identical over 20 fingerprint comparisons. The i7-10700 supports v2. Processors older than about 2009 can no longer run the build.

### 2b. Collector batch 117

Cherry-pick `06ee9f4a` ("incremental collector rescans only the written slots of a black table"). It touches `third_party/lua/lgc.h`, `lgcinc.c`, `ltable.c`, `lvm.c` and `docs/performance-lessons.md`. Batch 106 is already in the fork. Upstream proved it exact: the collector charges the same units in the same order, so collection moments do not move; only the time per unit falls. It targets the beat-end collector step, which is about 331 s (10.3% of beat time) in the heavy game. Expected: 1-3% of beat time; unmeasured here.

Verify with upstream's switches (`MOHO64_GC_VERIFYLOG`, `MOHO64_GC_VERIFYORDER`) on the gate replays and on the heavy replay.

### 2c. mimalloc for the game exe's C++ allocations

`src/app/new_delete.cpp` routes `operator new`/`delete` through mimalloc, but only the headless build compiles it (`tools/build_zig.py:84-85`, `-DMOHO64_MIMALLOC=1`). `ui/build_ui.py` does not, so the windowed game's C++ objects use the C runtime's heap. Add the file to the interface build with the same define and include path.

Upstream's audit (`985c06d8`) found no result that depends on address order and measured -18.4% on a 16,000-unit scene and about even on an M28 game. Expected here: about 1% of beat time, possibly a lower memory floor. This is the least certain of the three, so it goes last and is dropped if the measurement shows nothing or the interface misbehaves.

Risk specific to 2c: the interface, renderer, SDL and D3D12 code allocate and free across library boundaries. A block allocated by one allocator and freed by the other crashes. The build must replace new/delete for the whole executable, and a full game session (load, play, save, load, exit) must run clean with mimalloc's debug checks on (`ui/build_ui.py --mi-debug`, already in the fork at `:46`).

Measuring 2c: the headless build already uses mimalloc, so headless playback cannot show this change. 2c is measured by windowed playback of the heavy replay, three runs before and after, late window (author's call).

### Measurement for all of part 2

Headless playback of the heavy replay, late window, three runs each, before and after each commit. A change smaller than the spread between runs counts as no change. Then one windowed Lag Watch game at the end for the real figure.

### Acceptance

- Gate passes after each commit; fingerprints identical before and after.
- Each commit's measured change is recorded in `docs/benchmarks.md`.

### Results

Unchanged.

---

## Part 3. TvG veterancy fix mod

A new mod `mods/tvg-veterancy-fix`, loaded after `TvG_HavocVeterancy_lite` (uid `6a36be28-2424-44c9-9d39-2ac2cff84fff`), active only when that mod is. Wiring as for `build-range-x3-fix`: `mod_info.lua` with `requires`/`after`, a row in `ui/data/hook/lua/mods.lua:50-58`, a name in the list at `ui/app/main.cpp:398`.

### 3a. Stop the errors (always on)

Cause: TvG's `Blueprints.lua:40` skips UNTARGETABLE units, so they get no `XPperLevel`. Its `Unit.lua:17-36` sets `xp` and `XpModfier` only when `XPperLevel` exists, but line 41 forces `XPnextLevel = 100`. That passes `AddXP`'s guard (line 622) and fails on the arithmetic at 625. TvG's `DoTakeDamage` calls `AddXP` before the base `DoTakeDamage` (lines 679-687), so each error loses that target's hit. Count in the heavy game: 2,400 `xp` errors plus 152 `XpModfier` errors, 2,552 of 2,674.

Fix, in `hook/lua/sim/unit.lua`:

- `AddXP`: return at once when `self.xp` is nil.
- `XPOverTime`: return at once when `self.XpModfier` is nil.

Do not give those units `xp = 0`: they would start levelling, which the mod never intended.

Effect on play: energy beings (FAF XSL0402, BlackOps BSL0404 and others firing the unstable phason beam) deal their damage again; about 2,400 lost hits per long game, 427 of them killing blows. The storm gets stronger, as its mod intended. No speed gain is expected from this part: beats with errors were not slower.

### 3b. Throttle the XP ticker (lobby option, default decided by the owner)

TvG forks `XPOverTime` for every unit with `xpTimeStep` (`Unit.lua:44-47`), and a second copy whenever maintenance consumption turns on (`:54-56`), because the first handle is never stored. Most units wake every tick; T3 generic every 2, T3 naval 3, mobile experimentals 4, ACUs about 5, experimental structures 9. At 4,400 units that is roughly 3,800-4,400 resumes per beat. The cost is inferred at 4-12 ms of the 32 ms threads phase; part 1's profile gives the real figure.

Design:

- One ticker thread per unit at most: store the handle and do not fork a second.
- The ticker wakes every 10 ticks and adds 10 ticks' worth of XP, using the unit's own rate and level at wake time.
- `Sync.LevelProgress` is written only when the rounded percent or the level changes (override of `CheckVeteranLevel`, TvG `Unit.lua:171-184`).

Effect on play: XP arrives in 1-second steps, so a level-up can come up to 1 second later than stock TvG. Totals over time are the same except where a level change mid-second would have altered the rate; the difference is under one second of XP per level.

Gate for 3b: it ships only if part 1's profile shows TvG's ticker at 3 ms per beat or more late in the game. Below that it is not worth a behaviour change.

### Acceptance

- A test game with TvG and an Othuy: zero `xp`/`XpModfier` errors, and the storm's beams reduce target health.
- `game.log` lists the fix mod after TvG.
- With 3b on: resumes per beat from TvG's ticker fall by about 10 times (counted by the part 1 profiler), and units still reach the same levels within about a second.
- With TvG not in the mod list, the fix mod is not mounted and nothing changes.

### Results

Changed, on purpose, inside a mod that replays record. The engine is untouched.

---

## Part 4. Stop the collector's emergency freezes

### Problem

Three beats took 2.85-2.97 s (ticks 29537, 36812, 43581). The logs prove less than the first sweep claimed:

- Tick 29537: 2,846 ms inside one Lua collection, in the commands phase. This fits the collector finishing a whole cycle at once when the object count reaches its ceiling of 64 Mi objects (`third_party/lua/lgcinc.c:423-428`, `1136-1142`; default at `:1020`). The catch-up mode that should prevent this engages at `hard` 600% of the larger of the last two live estimates (`:1087-1089`). If that was near 14.18 M x 6 = 85.1 M, it sat above the ceiling and could never start.
- Tick 36812: 2,787 ms inside one Lua collection, in the threads phase.
- Tick 43581: 2,921 ms in the threads phase, not attributed (the profiler fault in part 1).

After an emergency the ceiling is raised to twice the object count (`lgcinc.c:1141`), so from the first freeze on it is at least 128 Mi. Catch-up at about 85 M then sits below it. So the ceiling explains the first freeze only. The second and third have another cause: a script calling `collectgarbage()` (it finishes the cycle on the spot, `lapi.c:1199-1200`), the `finishnow` path, or something not yet seen. The run logged no object counts, so this cannot be settled from the existing logs.

### Design

**Step 1, diagnosis (no behaviour change).** Add one log line whenever a cycle is finished in one go: the tick, the cause (ceiling, script call, `finishnow`), the object count, the ceiling, the catch-up threshold, and for a script call the Lua source and line. Play the heavy replay with it. This step is done after part 1, so the profiler attributes all three.

**Step 2, the fix, chosen by what step 1 shows.**

- *Ceiling* (expected for the first freeze): catch-up engages at the smaller of the current threshold and 75% of the current ceiling, raised or not:

  `behind = nobjects >= min(hardbase * hard / 100, ceiling * 3 / 4)`

  A new switch `MOHO64_GC_BEHINDCAP` (percent of the ceiling, default 75, 0 = old behaviour) allows A/B runs without a rebuild.
- *Script call to `collectgarbage()`*: with the fixes on and the incremental collector active, a full-collect request from a sim script starts or hurries a cycle (catch-up) and returns, in place of finishing it on the spot. `collectgarbage("count")` and classic mode are untouched. If the caller is one mod, name it in the report as well.
- *Something else*: stop and bring the finding back to the owner before designing a fix.

Expected: the freezes go. Their work spreads over a few hundred beats of roughly 25-35 ms collector steps instead of 16-20 ms, so average speed stays about the same or drops slightly while a cycle runs. Evidence that catch-up finishes a cycle in time: in cycle 24 it fired near 30.4 M objects and the cycle ended within about 550 beats. It is not guaranteed late in the game, when scripts re-dirty tables faster; the old emergency remains as the backstop.

### Results and validation

- Classic mode (original replays) does not use this collector, so those results cannot change.
- With the fixes on, collection moments move. The engine's hooks 7-10 (`docs/deviations.md:225-249`) exist so that collector timing does not reach game state, and the earlier pacing change (`21acc69c`) was validated as identical on 18 replays, the full gate and 20 fingerprint comparisons. This change repeats that validation and adds the heavy modded replay, because mod scripts that walk weak tables are not covered by those hooks.
- If the heavy replay's fingerprints differ with the fix on and off, the change is not shipped as default. It stays behind its switch, default off, and the owner decides.
- Upstream's lesson file warns against tuning collector timing for speed (`docs/performance-lessons.md:114-123`). This change is for freezes, not speed, and does not touch `pause`.

Order: part 2b lands first. It makes each collector unit cheaper, which shortens both the steps and any emergency.

Alongside step 1: an env-only trial on the heavy replay with `MOHO64_GC_HARD=450` (14.18 M x 4.5 = 63.8 M, just under the ceiling) and `MOHO64_GC_PHASES=1 MOHO64_STATS=1`. It can only speak for the first freeze.

### Acceptance

- Heavy replay playback: no collector step over 500 ms.
- Validation above passes, or the change ships default-off.
- Mean beat time over the late window is no more than 2% worse.

---

## Part 5. Faster per-beat picture copy

### Problem

After each tick the beat worker builds the picture's copy of the world (`SimFrames::Beat`, `render/sim_frames.cpp:354-769`), serially, before the next beat can start (`game_session.cpp:4000-4006`). Cost by game stage: 2.7 ms early, 15.7 ms whole-game mean, 21.7-23.6 ms late (p95 30). The 16-thread pool is idle at that moment. Nothing inside `Beat` is timed today.

`UnitViews` is also computed three times per beat: in `Beat` (`sim_frames.cpp:356`), in `DecideBeatSounds` (near `game_session.cpp:4212`) and in `RefreshUserUnits` (`ui/user/user_units.cpp:5777`).

### Design, in three steps, each measured

1. **Sub-timers.** Hitch-log notes inside `Beat` for: `UnitViews`, `UnitPoses`/`PosedBones`, `HiddenBones`, the unit loop, projectiles, `EntityViews`, props and effects. One late-game replay run decides what follows. No behaviour change.
2. **One `UnitViews` per beat.** Compute it once on the beat worker and share it with the sounds decision and the sync's unit refresh. The sim does not change between the tick's end and the sync, so the shared copy is not stale. It needs two buffers, because the scratch one is reused by the next beat while the frame thread may still read the previous.
3. **Parallel per-unit loops.** Run the top two timed loops on the pool with per-slot output. Rules from the code:
   - Must stay serial: `EffectEvents`, `TakeHits`, `TakeImpacts`, `TakeHealth`, `PropEvents` (they change the sim's lists), the name index, the `shellSince_`/`shellBy_` maps, and the bones append (needs a prefix sum over per-unit counts).
   - Pool tasks may not allocate (`src/core/workers.h:13`): use per-worker scratch in place of `PosedBones`' four vectors per unit.
   - `workers()` is non-const (`src/sim/sim.h:476`): pass the pool in.
   - Tasks read sim state only and never touch the Lua state.

Not in scope: making `ReconOf` rolling or `RefreshUserUnits` incremental. The first risks stale targeting and picking; the second gains little while 1,700 aircraft move every beat.

### Expected

About 8-12 ms per late beat if the per-unit loops dominate, which the sub-timers must confirm. Ten milliseconds is about 6% of a 172 ms late beat cycle.

### Acceptance

- A picture fingerprint (hash of the published frame data per beat) is identical with the parallel path on and off, over a full replay, including with `MOHO64_PAR_CHECK=shuffle`.
- Sim fingerprints unchanged.
- Late-window picture time per beat falls by at least 5 ms, or step 3 is not merged.
- No change in selection highlights, health bars, sounds or the interface's unit lists in a played session.

### Results

Unchanged. The picture and interface only read the sim.

---

## Part 6. Lag Watch v2, trimmed

Three additions to `tools/lagwatch/lagwatch.py` and the engine's log lines, so parts 1-5 can be proven on real games.

1. **Card-or-thread verdict.** Have the summary join `gpu.csv` (nvidia-smi, sampled every 2 s, `tools/lagwatch/lagwatch.py:107-111`) with the frame data. If upstream's long-frame log additions (`0ef5ca66`, `30730bfb`) carry the card's time per frame, port them (text appended at the line's end, so existing parsing keeps working). New engine-side card timing is not in scope (author's call). The summary then says, per 10-minute stretch, whether frames were limited by the card or by the frame thread.
2. **True Lua heap.** The stats line's heap figure is a 32-bit count that wraps at 4 GiB (`third_party/lua/llimits.h:50`, `lapi.c:1175`); the real heap peaked near 13 GB. Add a separate 64-bit byte counter for reporting only. `nblocks`, the threshold and the fingerprint's `lua` field stay as they are, because classic mode and fingerprints depend on them. The summary also flags any single collection over 1,000 ms as an emergency.
3. **Replay archive and run record.** At the end of each run, copy `LastGame.SCFAReplay` into the run folder and record in `run.json`: the exe's git commit and dirty flag, its build time, the mod list with uids, and the map. Every slow game becomes a repeatable benchmark with a known build.

Also in the summary, since part 1 makes it possible: the top script owners of the threads phase.

Not in scope: hang detection, HTML report, compare mode, log compression.

### Acceptance

- A Lag Watch run produces a run folder with the replay, a complete `run.json`, a summary with card-or-thread verdicts per stretch, a heap figure that can exceed 4 GB, and the script-owner table.
- With Lag Watch off, the game's behaviour and logs are as before.

### Results

Unchanged.

---

## Order of work and proof

| Step | Part | Results change? | Proof |
|---|---|---|---|
| 1 | 1: profiler fix, replay copy, headless profile | no | gate, fingerprints, profile table |
| 2 | 6.3 and 6.2: replay archive, run record, true heap | no | one Lag Watch run |
| 3 | 2a, 2b, 2c one at a time | no | gate, fingerprints, before/after on the replay |
| 4 | 3a: TvG error guard | yes, in a mod | test game with an Othuy |
| 5 | 4: freeze diagnosis, then the fix it points to | timing only; validated | diagnosis log, env trial, validation set |
| 6 | 5: picture copy, steps 1-3 | no | picture and sim fingerprints, timing |
| 7 | 3b: XP ticker throttle, if the profile supports it | yes, in a mod | resume counts, level check |
| 8 | 6.1: card time; then one full Lag Watch late game | no | the before/after figure for all six |

Each step is one or more small commits on a feature branch. A step that fails its proof is reverted, not patched over.

## Decisions for the owner

1. **Part 3a:** the storm and similar beams will hurt again in TvG games. Accept?
2. **Part 3b:** default on or off once measured, given XP in 1-second steps?
3. **Part 4:** if the heavy modded replay's results differ with the fix on, ship default-off, or accept the difference in games with the fixes on?
4. **Part 2a:** processors older than about 2009 can no longer run the build. Fine for a public fork?

## Left to the builder

- Per-state struct versus the minimum owner fix in part 1.
- Buffer layout for the shared `UnitViews` and the per-worker scratch in part 5.
- Names of new log fields and `run.json` keys.

## Known unknowns

- Whether the saved replay plays back identically on the current tree. If not, benchmarks use its shares plus a fresh Lag Watch game recorded on the new build.
- The real cost of TvG's ticker and of each loop inside the picture copy. Parts 1 and 5.1 measure them before anything depends on them.
- Whether catch-up can finish a cycle late in the game before the ceiling.
- What caused the second and third freezes. Part 4 step 1 finds out before any fix is written.
