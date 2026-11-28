"""Tests of Lag Watch's log reading and run record: python tools/lagwatch/test_lagwatch.py"""
import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lagwatch  # noqa: E402


@contextlib.contextmanager
def temp_dir():
    """A temporary folder, removed afterwards."""
    d = Path(tempfile.mkdtemp())
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


def import_heavy():
    """tools/bench/heavy.py, by the same path entry Lag Watch uses."""
    if lagwatch.BENCH not in sys.path:
        sys.path.insert(0, lagwatch.BENCH)
    import heavy
    return heavy

# Copied from the 2026-11-09 run's game.log (lagwatch\2026-11-09_10-54-21), the mod list and the game's start.
MOD_LINES = '''info: Mod list set to:
info:         [SIM] "All Faction Quantum Gate"      v02 (8b2d7222-e15d-42d5-9c4d-29e9fff00002) by jayTAC
info:         [SIM] "Build Range x3 fix (FA Remastered)" v01 (a3c94e10-7b52-4d8e-9c16-5f2d0e7b8a41) by FA Remastered
info:         [SIM] "Smart Tactical Missiles"       v21 (6BEA1FF0-5D8B-3656-0210-C359C5A5E849) by Uveso
info:         [SIM] "TvG_HavocVeterancy_Lite"       v07 (6a36be28-2424-44c9-9d39-2ac2cff84fff) by LordHavoc
info:  {
info:     6a36be28-2424-44c9-9d39-2ac2cff84fff = true
info:  }
'''
MAP_LINE = "info: LAGWATCH game-start map=Seton's Clutch armies=10\n"


def test_heap_true_field_wins():
    line = "moho64 stats tick 600: units 5 (aircraft 0, flying 0, dying 0), created 5, projectiles 0; lua heap 1024 KB (collector threshold 2048 KB), effect/decal/manipulator objects 0 (effects 0, decals to expire 0), lua heap true 13631488 KB"
    assert lagwatch.heap_mb(line) == 13312.0


def test_heap_old_line_still_parses():
    line = "moho64 stats tick 600: units 5 (aircraft 0, flying 0, dying 0), created 5, projectiles 0; lua heap 1024 KB (collector threshold 2048 KB), effect/decal/manipulator objects 0 (effects 0, decals to expire 0)"
    assert lagwatch.heap_mb(line) == 1.0


def test_run_record_reads_build_and_mods():
    rec = lagwatch.run_record("info: moho64: build abc1234+dirty\n" + MOD_LINES + MAP_LINE)
    assert rec["exe_commit"] == "abc1234" and rec["exe_dirty"] is True
    # (the brief wrote the name "TvG_HavocVeterancy_lite", the mod's folder; the log gives the mod's own name)
    assert {"name": "TvG_HavocVeterancy_Lite", "uid": "6a36be28-2424-44c9-9d39-2ac2cff84fff"} in rec["mods"]
    assert len(rec["mods"]) == 4
    assert rec["map"] == "Seton's Clutch"


def test_run_record_clean_build_and_nothing_else():
    rec = lagwatch.run_record("info: moho64: build abc1234\n")
    assert rec["exe_commit"] == "abc1234" and rec["exe_dirty"] is False
    assert rec["mods"] == [] and rec["map"] is None


def test_run_record_reads_the_build_stamp():
    # (core/build_stamp.h, since the upstream merge of 2026-11-28: ui/build_ui.py's "<commit12>[-dirty], moho64ui, ..."
    # and tools/build_zig.py's "<commit8>[+changes], built ..., x86-64-v2")
    rec = lagwatch.run_record("info: moho64ui: build 1ca911590abc-dirty, moho64ui, x86-64-v2\n")
    assert rec["exe_commit"] == "1ca911590abc" and rec["exe_dirty"] is True
    rec = lagwatch.run_record("info: moho64ui: build 1ca911590abc, moho64ui, x86-64-v2\n")
    assert rec["exe_commit"] == "1ca911590abc" and rec["exe_dirty"] is False
    rec = lagwatch.run_record("info: moho64: build 1ca91159+changes, built 2026-11-28 01:00, x86-64-v2, LTO\n")
    assert rec["exe_commit"] == "1ca91159" and rec["exe_dirty"] is True


def test_run_record_unstamped_build_is_not_a_commit():
    rec = lagwatch.run_record("info: moho64ui: build unstamped build\n")
    assert rec["exe_commit"] is None


# Copied from a replay run's game.log (lagwatch\pic8-base): no "Mod list set to:", only the blueprint loading's list.
BP_MOD_LINES = '''info: Active game mods for blueprint loading:
info:         "T2 T3 Storage FAF Rebalanced"  v91 (90b6f6c0-125a-11de-8c30-0800200c9a8c) by Ejionar & Varaxis
info:         "Total Mayhem"                  v137 (62e2j64a-TOMA-3652-01370-146as555a8u3) by Burnie
info: moho64ui: something else
'''


def test_run_record_mods_from_the_blueprint_list_without_a_lobby():
    rec = lagwatch.run_record("info: moho64: build abc1234\n" + BP_MOD_LINES)
    assert rec["mods"] == [{"name": "T2 T3 Storage FAF Rebalanced", "uid": "90b6f6c0-125a-11de-8c30-0800200c9a8c"},
                           {"name": "Total Mayhem", "uid": "62e2j64a-TOMA-3652-01370-146as555a8u3"}], rec["mods"]
    # the lobby's list wins when there is one
    rec = lagwatch.run_record(BP_MOD_LINES + MOD_LINES)
    assert len(rec["mods"]) == 4 and rec["mods"][0]["name"] == "All Faction Quantum Gate"


def test_archive_replay_missing_file():
    with temp_dir() as d:
        assert lagwatch.archive_replay(d, source=d / "nope.SCFAReplay") is None


def test_archive_replay_copies_only_a_newer_file():
    with temp_dir() as d:
        src = d / "LastGame.SCFAReplay"
        src.write_bytes(b"replay")
        out = d / "run"
        out.mkdir()
        # older than the run's start: an earlier game's replay, not this run's
        assert lagwatch.archive_replay(out, source=src, started=time.time() + 60) is None
        name = lagwatch.archive_replay(out, source=src, started=time.time() - 60)
        assert name and (out / name).read_bytes() == b"replay"
        assert src.read_bytes() == b"replay"  # (the original is only copied)


def test_archive_replay_keeps_an_earlier_copy():
    with temp_dir() as d:
        src = d / "LastGame.SCFAReplay"
        src.write_bytes(b"second")
        out = d / "run"
        out.mkdir()
        (out / "run.SCFAReplay").write_bytes(b"first")  # (a reused --out: the earlier run's copy)
        name = lagwatch.archive_replay(out, source=src, started=time.time() - 60)
        assert name == "run-2.SCFAReplay", name
        assert (out / "run.SCFAReplay").read_bytes() == b"first"
        assert (out / name).read_bytes() == b"second"


def test_verdict_card_when_gpu_pegged():
    gpu = [{"t": t, "util": 98} for t in range(0, 600, 2)]
    frames = [{"t": t, "ms": 40.0, "showing": 30.0} for t in range(0, 600)]
    assert lagwatch.limit_verdict(gpu, frames, 0, 600) == "card"


def test_verdict_thread_when_gpu_idle():
    gpu = [{"t": t, "util": 35} for t in range(0, 600, 2)]
    frames = [{"t": t, "ms": 40.0, "showing": 4.0} for t in range(0, 600)]
    assert lagwatch.limit_verdict(gpu, frames, 0, 600) == "frame thread"


def test_verdict_neither_between_70_and_90():
    gpu = [{"t": t, "util": 80} for t in range(0, 600, 2)]
    frames = [{"t": t, "ms": 40.0, "showing": 4.0} for t in range(0, 600)]
    assert lagwatch.limit_verdict(gpu, frames, 0, 600) == "neither"


def test_verdict_boundaries_90_is_card_70_is_not_thread():
    frames = [{"t": t, "ms": 40.0, "showing": 4.0} for t in range(0, 600)]
    assert lagwatch.limit_verdict([{"t": t, "util": 90} for t in range(0, 600, 2)], frames, 0, 600) == "card"
    assert lagwatch.limit_verdict([{"t": t, "util": 70} for t in range(0, 600, 2)], frames, 0, 600) == "neither"


def test_verdict_idle_card_short_frames_is_neither():
    gpu = [{"t": t, "util": 35} for t in range(0, 600, 2)]
    frames = [{"t": t, "ms": 33.0, "showing": 4.0} for t in range(0, 600)]  # (33 is not over 33)
    assert lagwatch.limit_verdict(gpu, frames, 0, 600) == "neither"


def test_verdict_empty_rows_is_neither():
    assert lagwatch.limit_verdict([], [], 0, 600) == "neither"
    # no card samples: an idle card cannot be told, however long the frames
    assert lagwatch.limit_verdict([], [{"t": 5, "ms": 200.0, "showing": 1.0}], 0, 600) == "neither"


def test_verdict_counts_only_the_stretch():
    gpu = [{"t": t, "util": 98} for t in range(0, 600, 2)] + [{"t": t, "util": 20} for t in range(600, 1200, 2)]
    frames = [{"t": t, "ms": 50.0, "showing": 2.0} for t in range(0, 1200)]
    assert lagwatch.limit_verdict(gpu, frames, 0, 600) == "card"
    assert lagwatch.limit_verdict(gpu, frames, 600, 1200) == "frame thread"
    assert lagwatch.limit_verdict(gpu, frames, 1200, 1800) == "neither"  # (a stretch with no samples)


GPU_CSV = '''gpu_pct, memory_pct, memory_used_mb, temperature_c, clock_mhz, pstate
25, 24, 1168, 53.12, 210, P8
13, 1, 1198, 54.09, 1665, P0
[N/A], 1, 1198, 54.16, 540, P0
23, 1, 1198, 54.16, 345, P0
'''


def test_read_gpu_rows_two_seconds_apart():
    with temp_dir() as d:
        (d / "gpu.csv").write_text(GPU_CSV, encoding="ascii")
        rows = lagwatch.read_gpu(d / "gpu.csv")
        # (a row that is not a number keeps its place in time but is left out)
        assert rows == [{"t": 0.0, "util": 25.0}, {"t": 2.0, "util": 13.0}, {"t": 6.0, "util": 23.0}]
        assert lagwatch.read_gpu(d / "none.csv") == []


def test_frame_rows_with_wall_none():
    # frames before the game's first sample have no wall: none of them places the clock, but each is still placed
    longs = [{"at_s": 5.0, "wall": None, "ms": 50.0, "showing": 1.0},
             {"at_s": 20.0, "wall": 10.0, "ms": 60.0, "showing": 2.0},
             {"at_s": 31.0, "wall": 20.0, "ms": 70.0, "showing": 3.0}]
    rows = lagwatch.frame_rows(types.SimpleNamespace(longs=longs))
    assert [r["t"] for r in rows] == [-5.5, 9.5, 20.5], rows
    # every frame without a wall: no offset to be had, no rows
    none = [{"at_s": 5.0, "wall": None, "ms": 50.0, "showing": 1.0}, {"at_s": 6.0, "ms": 50.0, "showing": 1.0}]
    assert lagwatch.frame_rows(types.SimpleNamespace(longs=none)) == []


LONG_LINE = ("info: moho64ui: long frame {n} ({at:.1f} s): 45.0 ms: before 0.0, wait 0.0, input 0.3, scripts 2.6, drawing 6.4 "
             "(recording 1.9), host 0.5, showing 30.0 (the world's picture 30.0)\n")


def test_verdict_lines_on_the_game_clock():
    # the window's clock runs 11 s behind the launch's (as in the 2026-11-09 run); the game starts at launch 100 s
    log = MAP_LINE
    for wall in range(0, 1300):
        log += f"info: LAGWATCH sample wall={wall}.00 sim={wall}.00 rate=0 asked=0 paused=false\n"
        log += LONG_LINE.format(n=wall, at=89 + wall + 0.5)
    with temp_dir() as d:
        (d / "game.log").write_text(log, encoding="utf-8")
        _, games, _, _ = lagwatch.read_log(d / "game.log")
    gpu = [{"t": float(t), "util": 97.0 if t < 700 else 30.0} for t in range(0, 1500, 2)]
    lines = lagwatch.verdict_lines(games[0], gpu, 100.0)
    text = "\n".join(lines)
    assert "0:00-10:00: **card**" in text, text
    assert "10:00-20:00: **frame thread**" in text, text
    assert "20:00-21:39" in text, text  # (the last, short stretch, to the game's last sample)
    assert "not saturation" in text, text  # (the caveat on what the card's use is)


TOTALS = '''# mode time; samples 10, sampled 1.0 s of Lua
# self_ms\ttotal_ms\tsamples\tcalls\tfunction
600.0\t700.0\t6\t0\tGetCombatThreatRating ...\\fa-remaster\\mods\\m28-variant\\lua\\ai\\m28unitinfo.lua:748
300.0\t300.0\t3\t0\tOnCreate /lua/sim/unit.lua:100
100.0\t100.0\t1\t0\tFoo /mods/somemod/lua/foo.lua:5
E\t1\t2\t3\tedge
'''


def test_script_owner_lines_from_the_totals():
    with temp_dir() as d:
        (d / "lua_totals.txt").write_text(TOTALS, encoding="utf-8")
        (d / "game.log").write_text("info: nothing hooked\n", encoding="utf-8")
        text = "\n".join(lagwatch.script_owner_lines(d, 1000))
        assert "| M28 | 0.60 | 60% | 0.600 |" in text, text
        assert "| FAF base | 0.30 | 30% | 0.300 |" in text, text
        assert "| other mods | 0.10 | 10% | 0.100 |" in text, text
    with temp_dir() as d:
        assert lagwatch.script_owner_lines(d, 1000) == []  # (no totals: no table)


def test_script_owner_lines_survive_an_error():
    with temp_dir() as d:
        (d / "lua_totals.txt").write_text(TOTALS, encoding="utf-8")
        # no game.log: heavy.owner_totals fails to read it; the summary gets one line instead of losing everything
        heavy = import_heavy()
        real = heavy.owner_totals
        heavy.owner_totals = lambda *a: (_ for _ in ()).throw(ValueError("broken"))
        try:
            lines = lagwatch.script_owner_lines(d, 1000)
        finally:
            heavy.owner_totals = real
        assert lines[0] == "script owners: unavailable (ValueError: broken)", lines
        assert sys.path.count(lagwatch.BENCH) == 1  # (put on the path once, however often it is called)


def test_heavy_imports_without_the_profile_folders():
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("LOCALAPPDATA", "USERPROFILE")}
    bench = str(Path(__file__).resolve().parents[1] / "bench")
    r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {bench!r}); import heavy"],
                       env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_hook_ranges_with_lines_between():
    heavy = import_heavy()
    with temp_dir() as d:
        base, a, b = d / "base.lua", d / "hooka.lua", d / "hookb.lua"
        base.write_text("1\n2\n3\n", encoding="ascii")
        a.write_text("a1\na2\n", encoding="ascii")
        b.write_text("b1\n", encoding="ascii")
        bp, ap, bpp = base.as_posix().lower(), a.as_posix(), b.as_posix()
        log = d / "game.log"
        log.write_text(f"info: Hooked {bp} with {ap}\ninfo: another state's line\n"
                       f"info: Hooked /lua/other.lua with /mods/x/hook/lua/other.lua\n"
                       f"info: Hooked {bp} with {bpp}\n"
                       f"info: Hooked {bp} with {ap}\ninfo: Hooked {bp} with {ap}\n", encoding="utf-8")
        ranges = heavy.hook_ranges(log, [f"f {bp}:2"])
        spans = [(lo, hi, part) for lo, hi, part, _ in ranges[bp]]
        # (the second part comes after a line between; the file loaded again adds nothing)
        assert spans == [(4, 5, ap), (6, 6, bpp)], spans


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("ok  ", name)
            except Exception as e:  # noqa: BLE001
                failed += 1
                print("FAIL", name, type(e).__name__, e)
    print(f"{failed} failed" if failed else "all passed")
    sys.exit(1 if failed else 0)
