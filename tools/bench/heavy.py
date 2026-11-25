"""heavy.py - the heavy modded replay as a benchmark: one saved game of 20 mods (2026-11-09, Lag Watch session
2026-11-09_10-54-21) played headless by build-zig/moho64.exe, with its log, per-beat fingerprint and timing.
docs/benchmarks.md section H1 has the numbers.

  heavy.py run NAME [--ticks N] [--env K=V]... [--mods-file FILE] [--no-profile]
  heavy.py compare NAME_A NAME_B
  heavy.py table NAME

run: plays the replay into %LOCALAPPDATA%\\FA Remastered\\lagwatch\\bench\\NAME\\ (game.log, stderr.txt, run.fp,
     luatotal.txt, result.json, and init.lua, the init it gives moho64). result.json: ticks, sim_seconds and
     ms_per_tick from moho64's own timing line; late_ms_per_tick, the runner's wall clock from the first stats tick
     (every 600th) at or after tick 36000 to the last one, per tick between; diverged_at, the first stats tick whose
     unit count is more than 2% off the live game's (null: none); exe_commit, the tree's commit and the program's
     build time.
compare: the beats both runs have, by tools/twocopies.py --compare (exit 0: identical, 1: differs).
table: the script-owner table of a run's luatotal.txt (not built yet).
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MOHO = ROOT / 'build-zig' / 'moho64.exe'
INIT = ROOT / 'speedtest' / 'init_speedtest_faf.lua'
OUR_MODS = ROOT / 'mods'
UIDS = Path(__file__).resolve().parent / 'uids_heavy.txt'
TWOCOPIES = ROOT / 'tools' / 'twocopies.py'
LAGWATCH = Path(os.environ['LOCALAPPDATA']) / 'FA Remastered' / 'lagwatch'
BENCH = LAGWATCH / 'bench'
REPLAY = LAGWATCH / 'replays' / '2026-11-09_heavy.SCFAReplay'
LIVE_LOG = LAGWATCH / '2026-11-09_10-54-21' / 'game.log'
LATE_TICK = 36000  # the late window: this tick to the end
DIVERGE_SHARE = 0.02  # a unit count further than this from the live game's counts as diverged
STATS_EVERY = 600  # MOHO64_STATS writes its "moho64 stats tick" lines every this many ticks (sim.cpp)

STATS = re.compile(r'moho64 stats tick (\d+): units (\d+)')
TIMING = re.compile(r'moho64: timing: .*?(\d+) ticks ([\d.]+) s \(([\d.]+) ms/tick\)')


def unit_counts(text):
    """tick -> units, from a log's "moho64 stats tick N: units U" lines."""
    return {int(t): int(u) for t, u in STATS.findall(text)}


def first_divergence(run, live):
    for tick in sorted(set(run) & set(live)):
        if abs(run[tick] - live[tick]) > DIVERGE_SHARE * max(live[tick], 1):
            return tick
    return None


def exe_commit():
    """The tree's HEAD (with -dirty when tracked files differ) and the program's build time. moho64.exe does not
    record its own commit, so the build time tells a rebuilt program from an older one."""
    git = lambda *a: subprocess.run(['git', *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    built = time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(MOHO.stat().st_mtime))
    dirty = '-dirty' if git('status', '--porcelain', '--untracked-files=no') else ''
    return f"{git('rev-parse', '--short=8', 'HEAD')}{dirty} (exe built {built})"


def write_init(path):
    """The speed test's FAF init (left as it is) and then the fork's own mods at /mods/<folder>, as moho64ui mounts
    them. moho64 mounts --our-mods only for --session, not for a --sim replay, so without this the replay plays
    without the M28 variant and the two fix mods its session names (it diverges by tick 600)."""
    mounts = ''.join(f"table.insert(path, {{ dir = '{d.as_posix()}', mountpoint = '/mods/{d.name}' }})\n"
                     for d in sorted(OUR_MODS.iterdir()) if (d / 'mod_info.lua').exists())
    path.write_text(f"dofile('{INIT.as_posix()}')\n{mounts}", encoding='latin-1')


def run(args):
    out = BENCH / args.name
    out.mkdir(parents=True, exist_ok=True)
    log, fp, luatotal, init = out / 'game.log', out / 'run.fp', out / 'luatotal.txt', out / 'init.lua'
    for old in (log, fp, luatotal, out / 'stderr.txt', out / 'result.json'):
        old.unlink(missing_ok=True)
    write_init(init)

    command = [str(MOHO), '--init', str(init), '--mods', str(args.mods_file), '--our-mods', str(OUR_MODS),
               '--sim', str(REPLAY), '--log', str(log)]
    if args.ticks:
        command += ['--ticks', str(args.ticks)]
    env = {k: v for k, v in os.environ.items() if not k.startswith('MOHO64_')}  # only what this run asks for
    env.update(MOHO64_THREADS='16', MOHO64_FIXES='1', MOHO64_STATS='1', MOHO64_FINGERPRINT=str(fp))
    if not args.no_profile:
        env.update(MOHO64_PROFILE='1', MOHO64_PROFILE_HITCH='100', MOHO64_PROFILE_LUATOTAL=str(luatotal))
    for kv in args.env:
        key, value = kv.split('=', 1)
        env[key] = value
    print('heavy: ' + subprocess.list2cmdline(command), flush=True)
    print('heavy: ' + ' '.join(f'{k}={v}' for k, v in sorted(env.items()) if k.startswith('MOHO64_')), flush=True)

    # The wall clock of each stats tick (every 600th) at or after LATE_TICK, stamped when its line first shows. The
    # line watched is the tick's line in run.fp, not the log's stats line: the log is written through a 4 KB buffer
    # that a quiet run fills only every ~2000 ticks, while a fingerprint line is ~570 bytes, so run.fp reaches the disk
    # every ~7 ticks.
    started = time.perf_counter()
    late = []  # (tick, wall seconds)
    offset, pending = 0, b''
    with open(out / 'stderr.txt', 'wb') as err:
        child = subprocess.Popen(command, env=env, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=err)
        print(f'heavy: pid {child.pid}', flush=True)
        while True:
            done = child.poll() is not None
            now = time.perf_counter()
            if fp.exists():
                with open(fp, 'rb') as f:
                    f.seek(offset)
                    chunk = f.read()
                offset += len(chunk)
                lines = (pending + chunk).split(b'\n')
                pending = lines.pop()
                for line in lines:
                    words = line.split(b' ', 2)
                    if len(words) < 3 or not words[1].isdigit() or int(words[1]) % STATS_EVERY:
                        continue  # ('#' lines, and the ticks between stats lines)
                    tick = int(words[1])
                    if tick >= LATE_TICK and (not late or tick > late[-1][0]):
                        late.append((tick, now))
                    print(f'heavy: tick {tick} at {now - started:.1f} s', flush=True)
            if done:
                break
            time.sleep(0.2)
    exit_code = child.returncode

    text = log.read_text(encoding='utf-8', errors='replace') if log.exists() else ''
    timing = TIMING.findall(text)
    ticks, sim_seconds, ms_per_tick = (int(timing[-1][0]), float(timing[-1][1]), float(timing[-1][2])) \
        if timing else (None, None, None)
    late_ms = None
    if len(late) >= 2 and late[-1][0] > late[0][0]:
        late_ms = round((late[-1][1] - late[0][1]) * 1000.0 / (late[-1][0] - late[0][0]), 2)
    live = unit_counts(LIVE_LOG.read_text(encoding='utf-8', errors='replace'))
    result = {'ticks': ticks, 'sim_seconds': sim_seconds, 'ms_per_tick': ms_per_tick, 'late_ms_per_tick': late_ms,
              'diverged_at': first_divergence(unit_counts(text), live), 'exe_commit': exe_commit()}
    (out / 'result.json').write_text(json.dumps(result, indent=1) + '\n')
    print(json.dumps(result), flush=True)
    print(f'heavy: exit code {exit_code}; {time.perf_counter() - started:.0f} s; {out}', flush=True)
    return 0 if exit_code == 0 and timing else 1


def compare(args):
    """The beats both runs have, compared by the lockstep tool's own reader."""
    fa, fb = BENCH / args.a / 'run.fp', BENCH / args.b / 'run.fp'
    return subprocess.run([sys.executable, str(TWOCOPIES), '--compare', str(fa), str(fb)]).returncode


def table(args):
    print(f'heavy: the script-owner table is not built yet (Task 2); the raw totals: {BENCH / args.name / "luatotal.txt"}')
    return 2


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('run', help='play the replay headless and time it')
    p.add_argument('name')
    p.add_argument('--ticks', type=int, help='stop after N ticks (default: the whole replay)')
    p.add_argument('--env', action='append', default=[], metavar='K=V', help='one more environment variable')
    p.add_argument('--mods-file', type=Path, default=UIDS, help='the mod uids, one per line')
    p.add_argument('--no-profile', action='store_true', help='without MOHO64_PROFILE and its Lua totals')
    p.set_defaults(func=run)
    p = sub.add_parser('compare', help="two runs' fingerprints, beat by beat")
    p.add_argument('a')
    p.add_argument('b')
    p.set_defaults(func=compare)
    p = sub.add_parser('table', help="a run's script-owner table")
    p.add_argument('name')
    p.set_defaults(func=table)
    args = parser.parse_args()
    for kv in getattr(args, 'env', []):
        if '=' not in kv:
            parser.error(f'--env wants K=V, not {kv}')
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
