# Six Improvements Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure where late-game sim time goes, then land six proven improvements: a working Lua profiler, three exact engine speedups, a TvG veterancy fix mod, a fix for the collector freezes, a faster per-beat picture copy, and a Lag Watch that can prove each gain.

**Architecture:** One benchmark runner plays the saved heavy replay headless and writes a log, a profile and a per-beat fingerprint. Every engine change is one commit, proven by comparing fingerprints and timing before and after on that replay. Changes that alter results live in a mod or behind a switch.

**Tech Stack:** C++ (zig toolchain, `tools/build_zig.py`, `ui/build_ui.py`), Lua 5.0 with the fork's incremental collector (`third_party/lua`), Python 3 (`tools/lagwatch/lagwatch.py`, `tools/twocopies.py`), FA mod Lua.

**Spec:** `docs/superpowers/specs/2026-11-24-six-improvements-design.md`

## Global Constraints

- The sim must reproduce the original's results beat for beat. An "exact" change is proven by identical `MOHO64_FINGERPRINT` files before and after.
- **The spec's gate (`tools/regress.py`) cannot run in this fork:** it needs oracle marks files (`regress_marks_*.json`) and recordings that are not in the repo. Proof here is fingerprint comparison with `tools/twocopies.py --compare A.fp B.fp` on the heavy replay and on a 6,000-tick speedtest session. Every "gate" in the spec means this.
- No build while a game is open (the link step fails). Before any build: `tasklist | grep -i moho64` must print nothing.
- A full headless playback of the heavy replay takes about 1-1.5 hours. Run it in the background. The spec's "three runs before and after" is cut to: two baseline runs (their difference is the noise), one run after each change. A change smaller than the noise counts as no change.
- Never edit: the owner's mods folder (`...\Supreme Commander Forged Alliance\mods\`), `%LOCALAPPDATA%\Gas Powered Games\...`, `%LOCALAPPDATA%\FA Remastered\Game.prefs`, `speedtest/` (reading and running its init files is fine), the Desktop shortcut.
- Fix mods live in `mods/` and follow `mods/build-range-x3-fix`.
- Commits: commit with the fork's no-reply address; message ends `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`. Never push.
- Work on a new branch `feat/six-improvements` cut from `remaster-fixes`. A step that fails its proof is reverted, not patched over.
- With `MOHO64_PROFILE` unset and Lag Watch off, behaviour and logs are unchanged, with two exceptions: every run logs
  `moho64: build <commit>` at its start, and the collector writes a `moho64 gc:` line at each of its events (a cycle
  finished at once, a ceiling raised) with no switch set (docs/profiling.md 8).

## Owner decisions still open

The design's four decisions were not answered at approval. The plan uses these defaults; each is one line to change.

| Decision | Default used | Where |
|---|---|---|
| 3a: beams hurt again in TvG games | yes | Task 6 |
| 3b: XP ticker throttle default | off (lobby option) | Task 9 |
| 4: results differ with the freeze fix | ship default-off | Task 7 |
| 2a: drop pre-2009 processors | yes | Task 4 |

## Review Focus

1. **A replay that does not play back as the same game.** The heavy replay predates `af7c3f0`. Expected: the runner reports the first tick where unit counts leave the live log by more than 2%, and timing tables say they hold only up to that tick. (Task 1, step 4.)
2. **Profiling on two threads at once.** The interface's Lua runs on the window thread while the sim's runs on the beat worker. Expected: no crash, no torn totals, sim figures unaffected by interface Lua. (Task 2, step 5.)
3. **TvG not in the mod list.** Expected: the fix mod is not mounted and `game.log` has no line naming it. (Task 6, step 5.)
4. **A unit that gains `xp` later** (upgraded or transferred between armies) while the guard is in place. Expected: it levels as stock TvG; the guard only skips units whose `xp` is nil at that call. (Task 6, step 3.)
5. **Lag Watch run with no replay file, or a game closed by a crash.** Expected: `run.json` records `"replay": null` and the summary is still written. (Task 3, step 2.)

---

## File map

| File | Change |
|---|---|
| `tools/bench/heavy.py` (new) | Benchmark runner for the heavy replay |
| `tools/bench/uids_heavy.txt` (new) | The game's 20 mod uids, one per line |
| `src/core/profile.h`, `src/core/profile.cpp` | Profiler state per Lua state |
| `src/sim/sim.cpp`, `src/script/threads.cpp`, `ui/user/user_state.cpp` | Profiler call sites |
| `tools/lagwatch/lagwatch.py`, `tools/lagwatch/test_lagwatch.py` (new) | Replay archive, run record, heap, verdicts |
| `third_party/lua/lstate.h`, `lmem.c`, `lapi.c`, `lgcinc.c` | 64-bit heap counter, freeze log, freeze fix |
| `tools/build_zig.py`, `ui/build_ui.py` | `-mcpu=x86_64_v2`, mimalloc in the game exe |
| `mods/tvg-veterancy-fix/` (new) | Fix mod |
| `ui/data/hook/lua/mods.lua`, `ui/app/main.cpp` | Fix mod wiring |
| `render/sim_frames.cpp`, `render/sim_frames.h`, `ui/app/game_session.cpp`, `ui/user/user_units.cpp` | Picture copy |
| `docs/benchmarks.md`, `docs/profiling.md`, `docs/deviations.md` | Results and switches |

---

### Task 1: Benchmark runner and baseline

**Files:**
- Create: `tools/bench/heavy.py`, `tools/bench/uids_heavy.txt`
- Modify: `docs/benchmarks.md` (new section "H1: the heavy modded replay")

**Interfaces:**
- Produces: `python tools/bench/heavy.py run NAME [--ticks N] [--env K=V]... [--mods-file FILE] [--no-profile]` → folder `%LOCALAPPDATA%\FA Remastered\lagwatch\bench\NAME\` holding `game.log`, `stderr.txt`, `run.fp`, `luatotal.txt`, `result.json` (`{"ticks", "sim_seconds", "ms_per_tick", "late_ms_per_tick", "diverged_at", "exe_commit"}`).
- Produces: `python tools/bench/heavy.py compare NAME_A NAME_B` → exit 0 and "identical N beats", or exit 1 and the first differing beat (wraps `tools/twocopies.py --compare`; compares the beats both runs have).
- Produces: `python tools/bench/heavy.py table NAME` → the script-owner table (Task 2 fills it in).
- Constant: replay path `%LOCALAPPDATA%\FA Remastered\lagwatch\replays\2026-11-09_heavy.SCFAReplay`.
- "Late window" everywhere in this plan: ticks 36000 to the end.

- [ ] **Step 1: Copy the replay.** Copy `%LOCALAPPDATA%\FA Remastered\replays\Mentalize\LastGame.SCFAReplay` to the constant path above. Check the copy is 361,438 bytes. Do not touch the original.

- [ ] **Step 2: Write `uids_heavy.txt`.** Take the 20 active mod uids from `%LOCALAPPDATA%\FA Remastered\lagwatch\2026-11-09_10-54-21\game.log` (the session's mod list near the start). One uid per line. The file must contain `6a36be28-2424-44c9-9d39-2ac2cff84fff` (TvG).

- [ ] **Step 3: Write `heavy.py run`.** It launches `build-zig/moho64.exe --init speedtest/init_speedtest_faf.lua --mods <mods file> --our-mods mods --sim <replay> --log <folder>/game.log [--ticks N]` with env `MOHO64_THREADS=16`, `MOHO64_FIXES=1`, `MOHO64_STATS=1`, `MOHO64_FINGERPRINT=<folder>/run.fp`, and unless `--no-profile`: `MOHO64_PROFILE=1`, `MOHO64_PROFILE_HITCH=100`, `MOHO64_PROFILE_LUATOTAL=<folder>/luatotal.txt`. stderr goes to `stderr.txt`. `ms_per_tick` comes from the `moho64: timing:` log line. `late_ms_per_tick`: the runner stamps its own wall clock when it first sees the `moho64 stats tick` line at or after tick 36000 and at the last such line, and divides by the ticks between. If the init file does not mount the owner's mods folder, pass `--folder` or `--drive` per `src/app/main.cpp:4`; do not edit `speedtest/`.

- [ ] **Step 4: Divergence check (Review Focus 1).** `run` compares each `moho64 stats tick N: units U` line with the same tick in the live log (`...\2026-11-09_10-54-21\game.log`) and stores in `diverged_at` the first tick where `U` differs by more than 2%, or `null`.

- [ ] **Step 5: Smoke run.** `python tools/bench/heavy.py run smoke --ticks 3000`. Expected: `result.json` exists, `ticks` 3000, `diverged_at` null, `run.fp` has 3,000 lines or more.

- [ ] **Step 6: Two baselines, in the background.** `run base-a` then `run base-b` (full length, both `--no-profile`). Then `compare base-a base-b`. Expected: identical. Record both `late_ms_per_tick` values; their difference is the noise figure for every later task. Record `diverged_at`.

- [ ] **Step 7: Speedtest fingerprint baseline.** `python tools/twocopies.py --session <the speedtest's session table> --seed 1 --ticks 6000` (arguments as `speedtest/run_speedtest.py:68-71` builds them). Keep the `.fp` as `bench/speedtest-base.fp`.

- [ ] **Step 8: Write section H1 in `docs/benchmarks.md`** (the replay, the command, the two baselines, the noise, `diverged_at`), and commit `tools/bench` + docs: `bench: runner and baseline for the heavy modded replay`.

**If `diverged_at` is not null:** stop after this task and tell the owner. Later timing then holds only up to that tick, and a fresh Lag Watch game on the current build is needed for the late window (spec, "Known unknowns").

---

### Task 2: Profiler state per Lua state

**Files:**
- Modify: `src/core/profile.h`, `src/core/profile.cpp`, `src/sim/sim.cpp:1031`, `src/sim/sim.cpp:2746-2754`, `src/script/threads.cpp:316-317`, `src/sim/command_stream.cpp` and `src/sim/entities.cpp` (their `prof::NextSource`/`NextLabel` calls), `third_party/lua/lapi.c`
- Modify: `tools/bench/heavy.py` (`table`), `docs/profiling.md`

**Interfaces:**
- Produces in `moho::prof`:
  - `void InstallLuaTimer(lua_State* simMain);` replaces `InstallLuaTimer()`. Registers the sim's main state.
  - `void AdoptSimThread();` called at the start of `Sim::Tick`; makes the calling thread the one whose sim Lua is measured.
  - `void NextSource(lua_State* L, int s);` and `void NextLabel(lua_State* L, const std::string& label);` replace the one-argument forms. They act only when `L` belongs to the sim's global state.
  - `double InterfaceLuaMs();` total outermost Lua time of every non-sim state.
- Produces: `LUA_API int lua_gpg_sameglobal(lua_State* a, lua_State* b);` (1 when both share a global state).
- The end-of-run profile on stderr gains one line: `interface Lua %.2f s`.

- [ ] **Step 1: Record the failing behaviour.** With the current windowed build: `python tools/lagwatch/lagwatch.py --lua-totals -- <the arguments that play the heavy replay for 3000 ticks>`. Expected today: the end profile shows threads-phase seconds far above its Lua seconds, and the totals file is empty or lists interface functions. Save the stderr as `bench/profiler-before.txt`.

- [ ] **Step 2: Move the state.** In `profile.cpp` put `g_depth, g_next, g_source, g_t0, g_sinceTake, g_bySource, g_beat*, g_nextLabel, g_curLabel, g_gcT0, g_tot*` into `struct State`. Keep two instances: `g_sim` and `g_ui`. A state is the sim's when `lua_gpg_sameglobal(L, simMain)`. `g_owner` becomes `std::atomic<std::thread::id>`, set by `AdoptSimThread()`.

- [ ] **Step 3: Fix the hooks.** `Enter`, `Exit`, `TotHook`: count into `g_sim` when the state is the sim's and the thread is the owner; into `g_ui` (time only, no per-function totals) when it is not the sim's. `GcHook`: use the picked state's own start time. `DumpLuaTotals` reads `g_sim` only.

- [ ] **Step 4: Update call sites.** `Sim::Sim` passes `state_->L()`; `Sim::Tick` calls `prof::AdoptSimThread()` beside the placement block; every `NextSource`/`NextLabel` caller passes its state. `user_state.cpp`'s chained collector hook needs no change once `GcHook` picks by state.

- [ ] **Step 5: Verify (Review Focus 2).** Build both exes. Repeat step 1's run. Expected: sim Lua seconds within 10% of the threads phase plus the script parts of other phases; a non-empty totals file whose top entries are sim scripts (`/lua/sim/`, `/mods/`); an `interface Lua` line; no crash over 3,000 ticks with `MOHO64UI_BEATS_HERE=1` and without.

- [ ] **Step 6: Exactness.** `heavy.py run prof-on --ticks 6000` and `run prof-off --ticks 6000 --no-profile`; `compare` each with `base-a`. Expected: identical. Speedtest fingerprint equals `speedtest-base.fp`.

- [ ] **Step 7: The owner table.** `heavy.py table NAME` reads `luatotal.txt` and prints the top 20 functions by self time and a per-owner total. Owner by path, case-insensitive, using the real folder names of the mods in `uids_heavy.txt`: M28's folder → M28, TvG's → TvG, BlackOps folders → BlackOps, Total Mayhem's → Total Mayhem, other `/mods/` → other mods, everything else → FAF base.

- [ ] **Step 8: The full profile, in the background.** `heavy.py run profile-1`. Then `table profile-1`. Paste the table into `docs/benchmarks.md` H1. Note TvG's `XPOverTime` ms per beat in the late window (needed by Task 9).

- [ ] **Step 9: Commit:** `profile: the Lua timer per Lua state (sim and interface apart)`.

---

### Task 3: Lag Watch: replay archive, run record, true heap

**Files:**
- Modify: `tools/lagwatch/lagwatch.py:119-147` (`play`), `:341-540` (`write_game`, `summarize`)
- Create: `tools/lagwatch/test_lagwatch.py`
- Modify: `third_party/lua/lstate.h` (global_State), the allocation accounting in `third_party/lua/lmem.c`, `third_party/lua/lapi.c:1174`, `src/sim/sim.cpp:3533-3538`, `tools/build_zig.py`, `ui/build_ui.py` (commit define)

**Interfaces:**
- Produces: `run.json` keys added: `"exe_commit"` (string), `"exe_dirty"` (bool), `"exe_built"` (ISO time), `"mods"` (list of `{"name","uid"}`), `"map"` (string), `"replay"` (file name in the run folder, or null).
- Produces: `LUA_API void lua_gpg_gcbytes64(lua_State* L, unsigned long long* inuse);` and text appended to the stats line: `, lua heap true %llu KB`.
- Produces: build define `MOHO64_GIT_COMMIT="<sha>[+dirty]"`, logged once at start as `moho64: build <sha>[+dirty]`.
- Produces in `lagwatch.py`: `def archive_replay(out: Path, source: Path | None = None, started: float = 0) -> str | None`, `def run_record(log_text: str) -> dict`, `def heap_mb(stats_line: str) -> float`.

- [ ] **Step 1: Write failing tests** in `test_lagwatch.py` (plain `assert`s, run with `python tools/lagwatch/test_lagwatch.py`):

```python
def test_heap_true_field_wins():
    line = "moho64 stats tick 600: units 5 (aircraft 0, flying 0, dying 0), created 5, projectiles 0; lua heap 1024 KB (collector threshold 2048 KB), effect/decal/manipulator objects 0 (effects 0, decals to expire 0), lua heap true 13631488 KB"
    assert lagwatch.heap_mb(line) == 13312.0

def test_heap_old_line_still_parses():
    line = "moho64 stats tick 600: units 5 (aircraft 0, flying 0, dying 0), created 5, projectiles 0; lua heap 1024 KB (collector threshold 2048 KB), effect/decal/manipulator objects 0 (effects 0, decals to expire 0)"
    assert lagwatch.heap_mb(line) == 1.0

def test_run_record_reads_build_and_mods():
    rec = lagwatch.run_record("info: moho64: build abc1234+dirty\n" + MOD_LINES + MAP_LINE)
    assert rec["exe_commit"] == "abc1234" and rec["exe_dirty"] is True
    assert {"name": "TvG_HavocVeterancy_lite", "uid": "6a36be28-2424-44c9-9d39-2ac2cff84fff"} in rec["mods"]

def test_archive_replay_missing_file():
    d = Path(tempfile.mkdtemp())
    assert lagwatch.archive_replay(d, source=d / "nope.SCFAReplay") is None
```

`MOD_LINES` and `MAP_LINE` are copied from the real log's format (first 200 lines of the 2026-11-09 `game.log`).

- [ ] **Step 2: Run them; expect failures** (`AttributeError: heap_mb`). Then implement the three functions. `archive_replay` copies `%LOCALAPPDATA%\FA Remastered\replays\<profile>\LastGame.SCFAReplay` only when its modified time is later than `started`; otherwise returns None (Review Focus 5). `play` calls both at the end of a run, including when the game exits with a non-zero code. Run the tests; expect pass.

- [ ] **Step 3: The 64-bit counter.** Add `unsigned long long nblocks64` to `global_State`, updated at the same place `nblocks` is. Nothing reads it except `lua_gpg_gcbytes64`. `nblocks`, `GCthreshold` and `fingerprint.cpp:343` are untouched.

- [ ] **Step 4: Stats line and build line.** Append the true-heap text at the END of the stats line. Both build scripts pass `-DMOHO64_GIT_COMMIT="..."` from `git rev-parse --short HEAD` plus `+dirty` when `git status --porcelain` is non-empty, only to the file that logs it (so other objects are not rebuilt each commit).

- [ ] **Step 5: Summary.** `summary.md` shows peak true heap, and lists any single Lua collection over 1,000 ms under "Collector emergencies" with its tick.

- [ ] **Step 6: Verify.** Build. `heavy.py run heap-1 --ticks 6000 --no-profile`; `compare` with `base-a`: identical (the counter must not move results). One short windowed Lag Watch run: `run.json` has all six keys, the replay is in the run folder.

- [ ] **Step 7: Commit:** `lagwatch: replay archive, run record, true Lua heap`.

---

### Task 4: Exact speedups 2a and 2b

**Files:**
- Modify: `tools/build_zig.py:53`, `ui/build_ui.py:59`
- Cherry-pick: `06ee9f4a` (`third_party/lua/lgc.h`, `lgcinc.c`, `ltable.c`, `lvm.c`, `docs/performance-lessons.md`)
- Modify: `docs/benchmarks.md`, `README.md` (minimum processor note)

- [ ] **Step 1: 2a.** Add `"-mcpu=x86_64_v2"` to `common` in both scripts. Delete `build-zig/obj` and `build-ui/obj` (objects do not track flags). Build both.
- [ ] **Step 2: Prove 2a.** `heavy.py run v2` (full, `--no-profile`, background); `compare v2 base-a` → identical. Speedtest fingerprint equals base. Record `late_ms_per_tick` against the baseline and noise in `docs/benchmarks.md`. Add to `README.md`: the build needs a processor with SSE4.2 and POPCNT (about 2009 or later).
- [ ] **Step 3: Commit:** `build: -mcpu=x86_64_v2 (upstream 2f358a5b)`.
- [ ] **Step 4: 2b.** `git cherry-pick -x 06ee9f4a`. Expected: clean (the fork's `third_party/lua` equals that commit's parent, apart from Task 3's counter; resolve by keeping both). Build.
- [ ] **Step 5: Prove 2b.** `heavy.py run b117` → `compare b117 v2` identical. Then `heavy.py run b117-verify --ticks 12000 --env MOHO64_GC_VERIFYORDER=1 --env MOHO64_GC_VERIFYLOG=1`: no verify failure in the log. Record timing.
- [ ] **Step 6: Commit** the benchmark note: `bench: batch 117 on the heavy replay`.

A change that shows less than the noise stays in if exact (both are upstream's), and the note says "no measurable change here".

---

### Task 5: mimalloc in the game exe (2c)

**Files:**
- Modify: `ui/build_ui.py` (add `src/app/new_delete.cpp` with `mi_inc + ["-DMOHO64_MIMALLOC=1"]`, as `tools/build_zig.py:84-85`)

- [ ] **Step 1: Baseline, windowed.** Play the heavy replay in `moho64ui.exe` through Lag Watch to tick 12,000, twice. Record mean beat ms over ticks 6000-12000 from each `summary.md`; their difference is this task's noise.
- [ ] **Step 2: Debug build first.** Add the file to the build. `python ui/build_ui.py --mi-debug --out build-ui-midebug`. Run one session: main menu → start a skirmish → play 5 minutes → save → load the save → exit to desktop. Expected: exit code 0, no mimalloc error line in stderr.
- [ ] **Step 3: Release build and measure.** Normal build; repeat step 1 once. Fingerprint of the windowed replay run equals the baseline's for the same beats.
- [ ] **Step 4: Decide.** Gain above the noise, or lower peak working set with no slowdown: commit `ui: new and delete on mimalloc in the game exe too`. Otherwise `git checkout ui/build_ui.py` and record "2c dropped: no measurable change" in `docs/benchmarks.md`.

---

### Task 6: TvG veterancy fix mod (3a)

**Files:**
- Create: `mods/tvg-veterancy-fix/mod_info.lua`, `mods/tvg-veterancy-fix/hook/lua/sim/unit.lua`, `mods/tvg-veterancy-fix/README.md`, `mods/tvg-veterancy-fix/test_orders.lua`
- Modify: `ui/data/hook/lua/mods.lua:51-58` (one row), `ui/app/main.cpp:399` (one name)

**Interfaces:**
- Produces: mod uid `7d2f4c1e-3a56-4b8f-9e21-0c6d5a8b4f37`, name `"TvG Havoc Veterancy fix (FA Remastered)"`, `requires` and `after` = `{ "6a36be28-2424-44c9-9d39-2ac2cff84fff" }`.
- Task 9 adds to the same `unit.lua`.

- [ ] **Step 1: Read TvG's `hook/lua/sim/Unit.lua`** in the owner's mods folder (read only): confirm `AddXP` at about line 622 and `XPOverTime` at about 44-56, and note the exact hook pattern TvG uses and the argument lists of both functions.

- [ ] **Step 2: Write the failing check.** `test_orders.lua` for `moho64 --session ... --sim-lua`: spawn one unit with category UNTARGETABLE and one normal unit, call `Damage()` on the untargetable one from the normal one, then log `"tvgfix: health " .. unit:GetHealth()`. Run with TvG mounted and the fix not: expected an `attempt to perform arithmetic on field 'xp'` error and unchanged health.

- [ ] **Step 3: Write the mod.**

```lua
-- hook/lua/sim/unit.lua
local TvGUnit = Unit
Unit = Class(TvGUnit) {
    AddXP = function(self, amount, ...)
        if not self.xp then return end
        return TvGUnit.AddXP(self, amount, unpack(arg))
    end,
    XPOverTime = function(self, ...)
        if not self.XpModfier then return end
        return TvGUnit.XPOverTime(self, unpack(arg))
    end,
}
```

Match the argument lists found in step 1. The guard reads `self.xp` at each call, so a unit that gains `xp` later levels as stock (Review Focus 4). `mod_info.lua` copies `mods/build-range-x3-fix/mod_info.lua` with the values under Interfaces. Add the row `['6a36be28-2424-44c9-9d39-2ac2cff84fff'] = '7d2f4c1e-3a56-4b8f-9e21-0c6d5a8b4f37',  -- TvG Havoc Veterancy lite: tvg-veterancy-fix` and the name `"tvg-veterancy-fix"`.

- [ ] **Step 4: Run step 2's check with the fix.** Expected: no `xp` error, health reduced.

- [ ] **Step 5: Wiring checks.** Build the game exe. Start a windowed game with TvG on: `game.log` lists the fix mod after TvG. Start one with TvG off: no line names `tvg-veterancy-fix` (Review Focus 3).

- [ ] **Step 6: Replay check.** `heavy.py run tvgfix --no-profile --mods-file <uids_heavy.txt plus the fix uid>`. Expected: zero `field 'xp'` and `field 'XpModfier'` errors in `game.log` (was 2,552). The fingerprint differs from base, as intended; note the first differing tick.

- [ ] **Step 7: Commit:** `mods: tvg-veterancy-fix (no xp errors, beam hits land)`. README states the play effect: energy-being beams and the Othuy storm deal damage in TvG games.

---

### Task 7: Collector freezes: diagnose, then fix

**Files:**
- Modify: `third_party/lua/lgcinc.c` (`finishcycle` callers at `:1088-1093`, `:1121`, `:1136-1142`; threshold at `:1089`), `third_party/lua/lapi.c:1197-1202`, `docs/deviations.md`, `docs/profiling.md`

**Interfaces:**
- Produces log line, one per event, always on: `moho64 gc: cycle finished at once: cause <ceiling|script|due>, objects <n>, ceiling <n>, catch-up at <n>, <ms> ms[, by <source>:<line>]`.
- Produces switches: `MOHO64_GC_BEHINDCAP` (percent of ceiling, default 75, 0 = off), `MOHO64_GC_SCRIPTFULL` (`now` = finish on the spot as today; `hurry` = enter catch-up and return; default set in step 7).

- [ ] **Step 1: The log line.** Pass a cause to the three places that finish a cycle at once. For `script`, `lapi.c` fills the source and line of the calling Lua function with `lua_getstack(L, 0, &ar)` / `lua_getinfo(L, "Sl", &ar)`. The line only reads state.
- [ ] **Step 2: Exactness of the log.** Build headless. `heavy.py run gclog --ticks 6000 --no-profile`; `compare` with base: identical.
- [ ] **Step 3: Diagnose, in the background.** `heavy.py run gclog-full` and `heavy.py run gchard450 --env MOHO64_GC_HARD=450`. Write down, for each "finished at once" line: tick, cause, objects, ceiling, caller. Expected from the spec: first freeze cause `ceiling`; the other two unknown.
- [ ] **Step 4: Decision point.** If every event's cause is `ceiling` or `script`, go on. If any is `due`, or the freezes do not appear as events at all, stop and report to the owner (spec: "Something else").
- [ ] **Step 5: The fix.** Implement only what step 3 showed:
  - `ceiling`: `behind = !urgent && inc->nobjects >= min(hardbase / 100 * hard, ceiling / 100 * behindcap)`, skipped when `behindcap` is 0.
  - `script`: with `MOHO64_GC_SCRIPTFULL=hurry`, `lua_setgcthreshold` in an incremental state sets a "behind until this cycle ends" flag and returns. `collectgarbage("count")` is a different path and is untouched. Classic mode never reaches this code.
- [ ] **Step 6: Acceptance run.** `heavy.py run gcfix` with the fix on. Expected: no collector step over 500 ms; `late_ms_per_tick` no more than 2% above `b117`'s.
- [ ] **Step 7: Validation.** `compare gcfix b117`. Speedtest fingerprint with the fix on against base. If both are identical: defaults are `BEHINDCAP=75` and `SCRIPTFULL=hurry`. If either differs: defaults are `0` and `now` (default-off), and the report to the owner gives the first differing tick.
- [ ] **Step 8: Docs and commit.** Add the switches to `docs/profiling.md` and a deviation entry to `docs/deviations.md` beside hooks 7-10. Commit: `lua: no whole-cycle freezes (catch-up before the ceiling, script full-collects hurried)`.

---

### Task 8: Picture copy

**Files:**
- Modify: `render/sim_frames.cpp:354-769`, `render/sim_frames.h`, `ui/app/game_session.cpp:4000-4006,4212`, `ui/user/user_units.cpp:5777`

**Interfaces:**
- Produces: `void SimFrames::Beat(const moho::Sim& sim, moho::WorkerPool* pool);` (pool may be null: serial).
- Produces: `const std::vector<moho::UnitView>& SimFrames::BeatViews() const;` the views of the last finished `Beat`, valid until the next sync (two buffers, swapped under `mutex_`).
- Produces switches: `MOHO64UI_PICTURE_TIMES=1` (sub-timer line per hitch beat: `picture: views %.2f poses %.2f hidden %.2f units %.2f projectiles %.2f entities %.2f props+effects %.2f`), `MOHO64UI_PICTURE_SERIAL=1` (force the serial path), `MOHO64UI_PICTURE_FP=<file>` (one hash per beat of the published frame data).

- [ ] **Step 1: Sub-timers and the picture fingerprint.** Add both switches' code; no other change. Build. Play the heavy replay windowed to tick 40,000 with both on. Record the late-window means per part in `docs/benchmarks.md`. Keep the `.fp` as `picture-base.fp`.
- [ ] **Step 2: Decision point.** Name the two largest parts. If the two largest per-unit loops together are under 8 ms, do steps 3-4 only and report (the spec's 5 ms bar for step 5 cannot be met).
- [ ] **Step 3: One `UnitViews` per beat.** `DecideBeatSounds` and `RefreshUserUnits` take `BeatViews()` in place of calling `moho::UnitViews`. Check both callers run after `Beat` for the same tick; where one can run before the first `Beat`, keep its own call for that case.
- [ ] **Step 4: Verify step 3.** Windowed replay to tick 12,000: picture fingerprint equals `picture-base.fp` for those beats; sim fingerprint equals base; `views` time counted once.
- [ ] **Step 5: Parallel loops.** Run the two largest per-unit loops through `pool` with per-slot output, following the spec's rules: `EffectEvents`, `TakeHits`, `TakeImpacts`, `TakeHealth`, `PropEvents`, the name index, `shellSince_`/`shellBy_` and the bones append stay serial; tasks do not allocate (per-worker scratch, sized before the parallel section); tasks read sim state only.
- [ ] **Step 6: Verify step 5.** Three windowed replay runs to tick 40,000: default, `MOHO64UI_PICTURE_SERIAL=1`, and `MOHO64_PAR_CHECK=shuffle`. All three picture fingerprints equal `picture-base.fp`. Sim fingerprints equal base. Late-window picture time falls by 5 ms or more; if not, revert step 5 and keep steps 1-4.
- [ ] **Step 7: Played check.** Ten minutes of a live skirmish: selection highlights, health bars, build previews, unit sounds and the unit lists behave as before.
- [ ] **Step 8: Commit** per step kept: `picture: beat sub-timers and fingerprint`, `picture: one UnitViews per beat`, `picture: per-unit loops on the pool`.

---

### Task 9: XP ticker throttle (3b), only if measured

**Gate:** do this task only if Task 2 step 8 showed TvG's `XPOverTime` at 3 ms per beat or more in the late window. Otherwise write "3b not built: <figure> ms per beat" in `docs/benchmarks.md` and skip.

**Files:**
- Modify: `mods/tvg-veterancy-fix/hook/lua/sim/unit.lua`, `mods/tvg-veterancy-fix/mod_info.lua` (lobby option), `mods/tvg-veterancy-fix/README.md`, `mods/tvg-veterancy-fix/test_orders.lua`

**Interfaces:**
- Produces: lobby option key `TvGFixXPTick`, values `"stock"` (default) and `"second"`.

- [ ] **Step 1: Failing check.** Extend `test_orders.lua`: with the option `second`, spawn 50 units, run 100 ticks, and count `XPOverTime` wake-ups through a counter the test wraps around the function. Expected before the change: about 5,000. Also record each unit's `xp` at tick 100 with the option `stock`.
- [ ] **Step 2: Implement.** With `second`: one ticker thread per unit (the handle stored in `self.TvGFixXPThread`; a second fork is refused while it is alive), waking every 10 ticks and adding 10 ticks' worth of XP at the unit's rate and level at wake time; `Sync.LevelProgress` written only when the rounded percent or the level changed.
- [ ] **Step 3: Verify.** Wake-ups about 500; each unit's `xp` at tick 100 within one second's worth of the `stock` figure; every unit reaches the same level.
- [ ] **Step 4: Measure.** `heavy.py run xptick` with the option on and the profiler: TvG's ticker ms per beat in the late window, before and after, into `docs/benchmarks.md`.
- [ ] **Step 5: Commit:** `mods: tvg-veterancy-fix: XP in one-second steps (option, off by default)`.

---

### Task 10: Lag Watch verdicts, and the closing game

**Files:**
- Modify: `tools/lagwatch/lagwatch.py` (`write_game`, `summarize`), `tools/lagwatch/test_lagwatch.py`, `docs/benchmarks.md`

**Interfaces:**
- Produces: `def limit_verdict(gpu_rows: list[dict], frame_rows: list[dict], start_s: float, end_s: float) -> str` returning `"card"`, `"frame thread"` or `"neither"`.

- [ ] **Step 1: Check upstream.** `git show 0ef5ca66 30730bfb --stat` and read whether the long-frame line gains the card's time. If it does and the change is confined to `ui/app/run_window.cpp` and the log text, cherry-pick it; if it needs renderer changes, skip it and say so in the commit message.
- [ ] **Step 2: Failing test.**

```python
def test_verdict_card_when_gpu_pegged():
    gpu = [{"t": t, "util": 98} for t in range(0, 600, 2)]
    frames = [{"t": t, "ms": 40.0, "showing": 30.0} for t in range(0, 600)]
    assert lagwatch.limit_verdict(gpu, frames, 0, 600) == "card"

def test_verdict_thread_when_gpu_idle():
    gpu = [{"t": t, "util": 35} for t in range(0, 600, 2)]
    frames = [{"t": t, "ms": 40.0, "showing": 4.0} for t in range(0, 600)]
    assert lagwatch.limit_verdict(gpu, frames, 0, 600) == "frame thread"
```

- [ ] **Step 3: Implement.** `"card"` when median card use in the stretch is 90% or more; `"frame thread"` when it is under 70% and the median long frame is over 33 ms; else `"neither"`. `summary.md` gets one verdict per 10-minute stretch, and the script-owner table from the totals file when `--lua-totals` was on. Run the tests: pass.
- [ ] **Step 4: Commit:** `lagwatch: card-or-thread verdict per stretch, script owners`.
- [ ] **Step 5: The closing game (the owner plays it).** Ask the owner to play one long modded game through Lag Watch on the final build. From its run folder, write the before/after table for all six parts into `docs/benchmarks.md` against the 2026-11-09 run: speed, late speed, freezes, script errors, picture time, peak true heap. Commit: `bench: the six improvements on a live late game`.

---

## Self-review notes

- Spec coverage: part 1 → Tasks 1-2; part 2 → Tasks 4-5; part 3 → Tasks 6, 9; part 4 → Task 7; part 5 → Task 8; part 6 → Tasks 3, 10. Order follows the spec's table.
- Deviations from the spec, both forced by what the repo holds: the gate is replaced by fingerprint comparison (no marks files in the fork), and "three runs before and after" is cut to two baselines plus one run per change (a full playback takes over an hour).
