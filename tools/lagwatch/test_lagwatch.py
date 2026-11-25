"""Tests of Lag Watch's log reading and run record: python tools/lagwatch/test_lagwatch.py"""
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lagwatch  # noqa: E402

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


def test_archive_replay_missing_file():
    d = Path(tempfile.mkdtemp())
    assert lagwatch.archive_replay(d, source=d / "nope.SCFAReplay") is None


def test_archive_replay_copies_only_a_newer_file():
    d = Path(tempfile.mkdtemp())
    src = d / "LastGame.SCFAReplay"
    src.write_bytes(b"replay")
    out = d / "run"
    out.mkdir()
    # older than the run's start: an earlier game's replay, not this run's
    assert lagwatch.archive_replay(out, source=src, started=time.time() + 60) is None
    name = lagwatch.archive_replay(out, source=src, started=time.time() - 60)
    assert name and (out / name).read_bytes() == b"replay"
    assert src.read_bytes() == b"replay"  # (the original is only copied)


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
