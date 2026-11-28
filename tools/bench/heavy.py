"""heavy.py - the heavy modded replay as a benchmark: one saved game of 20 mods (2026-11-09, Lag Watch session
2026-11-09_10-54-21) played headless by build-zig/moho64.exe, with its log, per-beat fingerprint and timing.
docs/benchmarks.md section H1 has the numbers.

  heavy.py run NAME [--ticks N] [--env K=V]... [--mods-file FILE] [--extra-mods-file FILE] [--no-profile] [--force]
  heavy.py compare NAME_A NAME_B
  heavy.py table NAME

run: plays the replay (the whole of it unless --ticks) into %LOCALAPPDATA%\\FA Remastered\\lagwatch\\bench\\NAME\\
     (game.log, stderr.txt, run.fp, luatotal.txt, result.json, and init.lua, the init it gives moho64; with the
     profile and past tick 36600, luatotal.36000.txt, the totals as dumped at beat 36000). result.json:
     ticks, sim_seconds and ms_per_tick from moho64's own timing line; late_ms_per_tick, the runner's wall clock from
     the first stats tick (every 600th) at or after tick 36000 to the last one, per tick between; diverged_at, the
     first stats tick whose unit count is more than 2% off the live game's (null: none); exe_commit, the program's
     own build (its log's "moho64: build <commit>" line; else the tree's HEAD, marked "(HEAD)") and its build time; exit_code, moho64's; and on a failed run "error", what went wrong.
     A folder that holds a finished run (result.json with ticks > 0) is kept unless --force. moho64 is stopped
     when run.fp has not grown for 15 minutes (before the first beat too) or on Ctrl+C.
compare: the beats both runs have, by tools/twocopies.py --compare (exit 0: identical, 1: differs).
table: a run's luatotal.txt: the top 20 functions by self time, the self time per owner (M28, TvG, BlackOps, Total
     Mayhem, other mods, FAF base: by the function's path; a mod's hooks are listed under the file they hook, at the
     lines after it, and are placed by the run's "Hooked" log lines and the files' lengths), and TvG's XPOverTime
     (its line in TvG's hook) in ms per beat (the whole run, and ticks 36000 to the end when the run has
     luatotal.36000.txt).
"""
import argparse
import json
import os
import re
import shutil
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


# (the folders under %LOCALAPPDATA% are read when used, not at import: Lag Watch imports this file for its owners)
def lagwatch_dir():
    return Path(os.environ['LOCALAPPDATA']) / 'FA Remastered' / 'lagwatch'


def bench_dir():
    return lagwatch_dir() / 'bench'


def replay_file():
    return lagwatch_dir() / 'replays' / '2026-11-09_heavy.SCFAReplay'


def live_log():
    return lagwatch_dir() / '2026-11-09_10-54-21' / 'game.log'


LATE_TICK = 36000  # the late window: this tick to the end
DIVERGE_SHARE = 0.02  # a unit count further than this from the live game's counts as diverged
STATS_EVERY = 600  # MOHO64_STATS writes its "moho64 stats tick" lines every this many ticks (sim.cpp)
# moho64's --ticks defaults to 0 (no beats); the whole replay is asked for with more ticks than any game has, and
# moho64 stops at the end of the replay's command stream (main.cpp RunSession).
WHOLE_REPLAY_TICKS = 1_000_000_000
STALL_SECONDS = 15 * 60  # run.fp not growing this long (from the launch, then from its last growth) is a hang
OUTPUTS = ('game.log', 'stderr.txt', 'run.fp', 'luatotal.txt', f'luatotal.{LATE_TICK}.txt', 'result.json', 'init.lua')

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


BUILD_LINE = re.compile(r'moho64: build ([^\s,]+)')  # (core/build_stamp.h: "<commit>[+changes], built ..., x86-64-v2")


def exe_commit(log_text=''):
    """The program's own build, from its log's "moho64: build <commit>[+dirty]" line, and its build time; without that
    line (an older program, no log yet) the tree's HEAD (with -dirty when tracked files differ), said as "(HEAD)".
    Raises if git or the program is missing."""
    built = time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(MOHO.stat().st_mtime))
    m = BUILD_LINE.search(log_text)
    if m:
        return f"{m.group(1)} (exe built {built})"
    git = lambda *a: subprocess.run(['git', *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    dirty = '-dirty' if git('status', '--porcelain', '--untracked-files=no') else ''
    return f"{git('rev-parse', '--short=8', 'HEAD')}{dirty} (HEAD; exe built {built})"


def write_init(path):
    """The speed test's FAF init (left as it is) and then the fork's own mods at /mods/<folder>, as moho64ui mounts
    them. moho64 mounts --our-mods only for --session, not for a --sim replay, so without this the replay plays
    without the M28 variant and the two fix mods its session names (it diverges by tick 600)."""
    mounts = ''.join(f"table.insert(path, {{ dir = '{d.as_posix()}', mountpoint = '/mods/{d.name}' }})\n"
                     for d in sorted(OUR_MODS.iterdir()) if (d / 'mod_info.lua').exists())
    path.write_text(f"dofile('{INIT.as_posix()}')\n{mounts}", encoding='latin-1')


def finished_ticks(out):
    """The ticks of the run whose result.json the folder holds (0: none, unreadable, or a failed run's)."""
    try:
        return int(json.loads((out / 'result.json').read_text()).get('ticks') or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        return 0


def run(args):
    out = bench_dir() / args.name
    kept = finished_ticks(out)
    if kept > 0 and not args.force:
        print(f'heavy: {out} holds a finished run ({kept} ticks); give another name, or --force to replace it',
              flush=True)
        return 2
    # Everything needed after the game is read now, so a missing piece fails before the hour of play, not after.
    try:
        live = unit_counts(live_log().read_text(encoding='utf-8', errors='replace'))
        commit = exe_commit()  # (HEAD's, until the run's log names the build)
    except (OSError, subprocess.SubprocessError) as e:
        print(f'heavy: cannot start: {e}', flush=True)
        return 2
    if not live:
        print(f'heavy: cannot start: no "moho64 stats tick" lines in the live log {live_log()}', flush=True)
        return 2

    out.mkdir(parents=True, exist_ok=True)
    log, fp, luatotal, init = out / 'game.log', out / 'run.fp', out / 'luatotal.txt', out / 'init.lua'
    for old in [out / name for name in OUTPUTS] + list(out.glob('run.fp.*')):  # (run.fp.detail and the like too)
        old.unlink(missing_ok=True)
    write_init(init)

    command = [str(MOHO), '--init', str(init), '--mods', str(args.mods_file), '--our-mods', str(OUR_MODS),
               '--sim', str(replay_file()), '--log', str(log), '--ticks', str(args.ticks or WHOLE_REPLAY_TICKS)]
    if args.extra_mods_file:
        command += ['--extra-mods', str(args.extra_mods_file)]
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
    # every ~7 ticks. run.fp's growth is also the sign of life: none for STALL_SECONDS and moho64 is stopped.
    started = time.perf_counter()
    late = []  # (tick, wall seconds)
    snapped = False
    offset, pending, grew = 0, b'', started
    error = None
    with open(out / 'stderr.txt', 'wb') as err:
        child = subprocess.Popen(command, env=env, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=err)
        print(f'heavy: pid {child.pid}', flush=True)
        try:
            while True:
                done = child.poll() is not None
                now = time.perf_counter()
                if fp.exists():
                    with open(fp, 'rb') as f:
                        f.seek(offset)
                        chunk = f.read()
                    if chunk:
                        grew = now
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
                        # (luatotal.txt is dumped every 3000 beats: the one of beat LATE_TICK is kept for table's
                        # late window, copied well after that dump and well before the next)
                        if tick >= LATE_TICK + STATS_EVERY and not snapped and luatotal.exists():
                            shutil.copyfile(luatotal, out / f'luatotal.{LATE_TICK}.txt')
                            snapped = True
                        print(f'heavy: tick {tick} at {now - started:.1f} s', flush=True)
                if done:
                    break
                if now - grew > STALL_SECONDS:
                    error = (f'stalled: run.fp did not grow for {now - grew:.0f} s '
                             f'({"before the first beat" if offset == 0 else f"after {offset} bytes"}); moho64 stopped')
                    break
                time.sleep(0.2)
        except KeyboardInterrupt:
            error = 'interrupted (Ctrl+C); moho64 stopped'
        finally:
            if child.poll() is None:  # (a stall, Ctrl+C or an error here: stop the program this run started)
                child.kill()
                child.wait()
    exit_code = child.returncode

    text = log.read_text(encoding='utf-8', errors='replace') if log.exists() else ''
    try:
        commit = exe_commit(text)
    except (OSError, subprocess.SubprocessError):
        pass  # (keep the one read before the run)
    timing = TIMING.findall(text)
    ticks, sim_seconds, ms_per_tick = (int(timing[-1][0]), float(timing[-1][1]), float(timing[-1][2])) \
        if timing else (None, None, None)
    late_ms = None
    if len(late) >= 2 and late[-1][0] > late[0][0]:
        late_ms = round((late[-1][1] - late[0][1]) * 1000.0 / (late[-1][0] - late[0][0]), 2)
    if error is None:
        if not timing:
            error = 'no "moho64: timing:" line in the log'
        elif ticks == 0:
            error = 'moho64 played 0 ticks'
        elif exit_code != 0:
            error = f'moho64 exit code {exit_code}'
    result = {'ticks': ticks, 'sim_seconds': sim_seconds, 'ms_per_tick': ms_per_tick, 'late_ms_per_tick': late_ms,
              'diverged_at': first_divergence(unit_counts(text), live), 'exe_commit': commit, 'exit_code': exit_code}
    if error:
        result['error'] = error
    (out / 'result.json').write_text(json.dumps(result, indent=1) + '\n')
    print(json.dumps(result), flush=True)
    print(f'heavy: exit code {exit_code}; {time.perf_counter() - started:.0f} s; {out}', flush=True)
    if error:
        print(f'heavy: FAILED: {error}', flush=True)
    return 1 if error else 0


def compare(args):
    """The beats both runs have, compared by the lockstep tool's own reader."""
    fa, fb = bench_dir() / args.a / 'run.fp', bench_dir() / args.b / 'run.fp'
    return subprocess.run([sys.executable, str(TWOCOPIES), '--compare', str(fa), str(fb)]).returncode


# table: a function's owner by its source path (lower case, / for \). The folders are the real ones of the mods in
# uids_heavy.txt; a short_src cut to "...<end of a folder>/..." is matched by that end.
OWNERS = [('M28', ('m28-variant',)),
          ('TvG', ('tvg_havocveterancy_lite',)),
          ('BlackOps', ('blackopsfaf-acus', 'blackopsfaf-exunits', 'blackopsfaf-unleashed')),
          ('Total Mayhem', ('totalmayhem',))]
OWNER_ORDER = [o for o, _ in OWNERS] + ['other mods', 'FAF base']
SNAPSHOT = f'luatotal.{LATE_TICK}.txt'  # run's copy of luatotal.txt as dumped at beat LATE_TICK (for the late window)


def owner_of(function):
    """The owner of a luatotal.txt function ("name short_src:line" or "name [C]")."""
    path = function.split(' ', 1)[1].lower().replace('\\', '/') if ' ' in function else ''
    for owner, folders in OWNERS:
        if any(f'/{d}/' in path for d in folders):
            return owner
    if path.startswith('...') and '/' in path:  # (the folder's start cut off)
        cut = path[3:].split('/', 1)[0]
        for owner, folders in OWNERS:
            if len(cut) >= 4 and any(d.endswith(cut) for d in folders):
                return owner
    return 'other mods' if '/mods/' in path else 'FAF base'


def vault_mods():
    """The game's own mods folder (read only), read when used."""
    return Path(os.environ['USERPROFILE']) / 'OneDrive' / 'Documents' / 'My Games' / 'Gas Powered Games' / \
        'Supreme Commander Forged Alliance' / 'mods'


GAMEDATA = Path('C:/ProgramData/FAForever/gamedata')


def lines_of(data):
    """The lines a part adds to a hooked chunk (LoadScriptWithHooks adds a newline where a file lacks one)."""
    return data.count(b'\n') + (1 if data and not data.endswith(b'\n') else 0)


def read_mounted(name, archive=None):
    """A file of the game's file system as bytes, or None: /mods/<folder>/... from our mods or the vault, an absolute
    path (the engine's own fixes) as it is, any other path from FAF's gamedata archives (`archive` first)."""
    import zipfile
    if name.startswith('/mods/'):
        folder, _, rest = name[len('/mods/'):].partition('/')
        for root in (OUR_MODS, vault_mods()):
            p = root / folder / rest
            if p.is_file():
                return p.read_bytes()
        return None
    if re.match(r'^[a-z]:[\\/]', name, re.I):
        p = Path(name)
        return p.read_bytes() if p.is_file() else None
    archives = sorted(GAMEDATA.glob('*'), key=lambda p: p.name.lower() != (archive or '').lower())
    for a in archives:
        try:
            with zipfile.ZipFile(a) as z:
                for n in z.namelist():
                    if '/' + n.lower() == name.lower():
                        return z.read(n)
        except (zipfile.BadZipFile, OSError):
            continue
    return None


def hook_ranges(log, rows):
    """{hooked file: [(first line, last line, hook part)]} for the hooked chunks the totals name: a mod's hook is joined
    to the file it hooks (script_state.cpp LoadScriptWithHooks), so its functions are listed under that file's path at
    the lines after it. The parts and their order are those of the log's "Hooked X with Y" lines for X up to the first
    part named twice (the file loaded again), whatever lines come between them; a file whose parts cannot all be read
    is left out (its functions stay FAF base)."""
    order, done = {}, set()
    for line in log.read_text(encoding='utf-8', errors='replace').splitlines():
        m = re.search(r'Hooked (\S+) with (.+)$', line)
        if not m:
            continue
        base, part = m.group(1).lower(), m.group(2).strip()
        if base in done:
            continue
        parts = order.setdefault(base, [])
        if part in parts:
            done.add(base)  # (loaded again: the first load's parts are the order)
            continue
        parts.append(part)
    ranges = {}
    for base, parts in order.items():
        src = next((n.split(' ', 1)[1] for n in rows if ' ' in n
                    and n.split(' ', 1)[1].lower().replace('\\', '/').rsplit(':', 1)[0].endswith(base)), None)
        if src is None:
            continue
        m = re.search(r'[\\/]([^\\/]+\.(?:nx2|faf|scd|zip))[\\/]', src, re.I)
        data = read_mounted(base, m.group(1) if m else None)
        if data is None:
            continue
        at, spans = lines_of(data), []
        for part in parts:
            d = read_mounted(part)
            if d is None:
                spans = None
                break
            spans.append((at + 1, at + lines_of(d), part, d))
            at += lines_of(d)
        if spans:
            ranges[base] = spans
    return ranges


def place_of(function, ranges):
    """(hooked file, line, hook part or None) of a function listed under a hooked file, else None."""
    if ' ' not in function:
        return None
    where = function.split(' ', 1)[1].lower().replace('\\', '/')
    path, _, line = where.rpartition(':')
    if not line.isdigit():
        return None
    for base, spans in ranges.items():
        if path.endswith(base):
            n = int(line)
            return base, n, next((p for a, b, p, _ in spans if a <= n <= b), None)
    return None


def read_totals(path):
    """(header line, {function: (self_ms, total_ms)}) of a luatotal.txt (functions only, not its edges)."""
    head, rows = '', {}
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        if line.startswith('#'):
            head = head or line.lstrip('# ')
            continue
        parts = line.split('\t')
        if len(parts) == 5 and parts[0] != 'E':
            a, b = rows.get(parts[4], (0.0, 0.0))  # (two functions can print alike: summed)
            rows[parts[4]] = (a + float(parts[0]), b + float(parts[1]))
    return head, rows


def owner_in(name, ranges):
    """A function's owner: by its path; a function in a hooked chunk's hook lines by the hook's path."""
    place = place_of(name, ranges)
    return owner_of('? ' + place[2]) if place and place[2] else owner_of(name)


def owner_totals(path, log=None):
    """(header, rows, ranges, {owner: self ms} in OWNER_ORDER) of a Lua totals file (MOHO64_PROFILE_LUATOTAL's), the
    hooks placed by `log`'s "Hooked" lines when it exists. Lag Watch's summary uses it too."""
    head, rows = read_totals(path)
    ranges = hook_ranges(log, rows) if log is not None and log.exists() else {}
    owners = {o: 0.0 for o in OWNER_ORDER}
    for name, (self_ms, _) in rows.items():
        owners[owner_in(name, ranges)] += self_ms
    return head, rows, ranges, owners


def table(args):
    """The top 20 functions by self time, the self time per owner, and TvG's XPOverTime per beat (the whole run, and
    the late window when the run has its snapshot)."""
    out = bench_dir() / args.name
    path = out / 'luatotal.txt'
    if not path.exists():
        print(f'heavy: no {path} (a run with the profile on writes it)')
        return 2
    head, rows, ranges, owners = owner_totals(path, out / 'game.log')
    ticks = finished_ticks(out)
    own = lambda name: owner_in(name, ranges)
    per = lambda ms, n: f'{ms / n:8.3f}' if n else '       -'
    print(f'heavy table {args.name}: {head}; {ticks or "?"} ticks (ms/beat over those)')
    print('\nTop 20 functions by self time:')
    print(f'  {"self ms":>10} {"ms/beat":>8} {"total ms":>10}  {"owner":<12}  function')
    for name, (self_ms, total_ms) in sorted(rows.items(), key=lambda kv: -kv[1][0])[:20]:
        print(f'  {self_ms:10.1f} {per(self_ms, ticks)} {total_ms:10.1f}  {own(name):<12}  {name}')
    all_ms = sum(owners.values()) or 1.0
    print('\nPer owner (self time, which adds up to the sampled Lua):')
    print(f'  {"owner":<12} {"self s":>9} {"share":>6} {"ms/beat":>8}')
    for o in OWNER_ORDER:
        print(f'  {o:<12} {owners[o] / 1000:9.2f} {100 * owners[o] / all_ms:5.1f}% {per(owners[o], ticks)}')
    print(f'  {"all":<12} {all_ms / 1000:9.2f} {100.0:5.1f}% {per(all_ms, ticks)}')
    print(f'  (a mod\'s hooks are listed under the file they hook, at the lines after it: {len(ranges)} hooked files '
          'placed by the run\'s "Hooked" log lines; the functions of any other count by their path)')

    # TvG's XPOverTime: a thread's function (named "?" in the totals), at its line in TvG's hook of /lua/sim/unit.lua
    xp_at = set()
    for base, spans in ranges.items():
        for a, _, part, data in spans:
            if '/tvg_havocveterancy_lite/' in part.lower():
                for i, text in enumerate(data.decode('utf-8', 'replace').splitlines()):
                    if re.match(r'\s*XPOverTime\s*=\s*function', text):
                        xp_at.add((base, a + i))

    def xp(rows_):
        hits = {n: v for n, v in rows_.items() if n.split(' ', 1)[0] == 'XPOverTime'
                or (place_of(n, ranges) or (None, None))[:2] in xp_at}
        return hits, sum(v[0] for v in hits.values()), sum(v[1] for v in hits.values())
    hits, xs, xt = xp(rows)
    print('\nTvG XPOverTime' + (':' if hits else ': not in the totals'))
    for n in hits:
        print(f'  ({n})')
    if hits:
        print(f'  whole run:   self {per(xs, ticks).strip()} ms/beat, total {per(xt, ticks).strip()} ms/beat '
              f'({xs:.1f} / {xt:.1f} ms over {ticks or "?"} ticks)')
    snap = out / SNAPSHOT
    if hits and snap.exists() and ticks > LATE_TICK:
        _, early = read_totals(snap)
        _, es, et = xp(early)
        n = ticks - LATE_TICK
        print(f'  late window: self {per(xs - es, n).strip()} ms/beat, total {per(xt - et, n).strip()} ms/beat '
              f'(ticks {LATE_TICK}-{ticks}: {xs - es:.1f} / {xt - et:.1f} ms; {SNAPSHOT} minus the end)')
    elif hits:
        print(f'  late window: none (the run has no {SNAPSHOT}: it ended before tick {LATE_TICK + STATS_EVERY}, or ran '
              'without the profile)')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('run', help='play the replay headless and time it')
    p.add_argument('name')
    p.add_argument('--ticks', type=int, help='stop after N ticks (default: the whole replay)')
    p.add_argument('--env', action='append', default=[], metavar='K=V', help='one more environment variable')
    p.add_argument('--mods-file', type=Path, default=UIDS, help='the mod uids, one per line')
    p.add_argument('--extra-mods-file', type=Path, default=None,
                   help="mod uids played in addition to the replay's own (moho64 --extra-mods; the replay header's "
                        "mod list wins over --mods-file), e.g. a fix mod the game did not have")
    p.add_argument('--no-profile', action='store_true', help='without MOHO64_PROFILE and its Lua totals')
    p.add_argument('--force', action='store_true', help='replace a finished run of the same name')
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
