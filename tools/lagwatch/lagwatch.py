"""Lag Watch: plays FA Remastered with its timing logs on, samples the hardware, and writes what slowed the game down.

Usage (from a shortcut, with pythonw, or a terminal):
    lagwatch.py [--hitch-ms 100] [--long-frame-ms 33] [--lua-totals] [--no-gpu] [--out FOLDER] [-- <more game arguments>]
    lagwatch.py --summarize FOLDER      (write summary.md again from a finished run's files)

Each run gets a folder under %LOCALAPPDATA%\\FA Remastered\\lagwatch\\<date_time>: game.log (the game's log with the timing lines),
system.csv (once a second: process, threads, memory, disk, cores), gpu.csv, stdout.txt, stderr.txt (the end-of-run profile), run.json (with
the exe's commit, the mods, the map), <run>.SCFAReplay (a copy of the game's LastGame replay when the run wrote one), lua_totals.txt (with
--lua-totals), and summary.md, which is written when the game closes, a crash included. The summary says for each 10 minutes of a game
whether the card or the frame thread held the frame rate, and with --lua-totals the Lua time per script owner (tools/bench/heavy.py's
owners). Nothing else on the PC is changed.
"""
import argparse
import csv
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
import traceback
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
EXE = REPO / 'build-ui' / 'moho64ui.exe'
SAMPLER = HERE / 'sampler.lua'
INIT = 'C:/ProgramData/FAForever/bin/init_faf.lua'
HOME = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'FA Remastered' / 'lagwatch'
REPLAYS = HOME.parent / 'replays'  # (the game's own: <profile>\LastGame.SCFAReplay, only ever copied from)
NO_WINDOW = 0x08000000

EXIT_NAMES = {
    0: 'closed normally',
    0xC0000409: 'the game stopped itself (abort / fail-fast, 0xC0000409)',
    0xC0000005: 'crash: access violation (0xC0000005)',
    0xC00000FD: 'crash: stack overflow (0xC00000FD)',
    0xC0000374: 'crash: heap corruption (0xC0000374)',
    0xC0000017: 'out of memory (0xC0000017)',
}

CSV_COLUMNS = ['elapsed_s', 'game_cpu_pct', 'thread1_pct', 'thread2_pct', 'thread3_pct', 'thread4_pct', 'threads_over_50pct', 'working_set_mb',
               'private_mb', 'page_faults_per_s', 'read_mb_s', 'write_mb_s', 'handles', 'threads', 'system_cpu_pct', 'busiest_core_pct',
               'available_mb', 'disk_read_mb_s', 'disk_write_mb_s', 'game_no']


# ---- while the game runs ----

def games_started(path, pos, count):
    """How many games have begun, read from the log's new whole lines (the game flushes every line). The game's own clock restarts with each
    game, so this is what ties a game to its rows in system.csv."""
    try:
        with open(path, 'rb') as f:
            f.seek(pos)
            data = f.read()
    except OSError:
        return count, pos
    whole = data.rfind(b'\n') + 1
    return count + data[:whole].count(b'LAGWATCH game-start'), pos + whole


def sample_system(pid, out, stop):
    """Once a second until `stop`: one row of system.csv. Flushed row by row, so a crash loses nothing."""
    import psutil
    proc = psutil.Process(pid)
    start = time.perf_counter()
    psutil.cpu_percent(percpu=True)
    last_t = start
    last_cpu = last_io = last_faults = last_disk = None
    last_threads = {}
    log_pos = game_no = 0
    with open(out / 'system.csv', 'w', newline='', encoding='ascii', buffering=1) as f:
        w = csv.writer(f)
        w.writerow(CSV_COLUMNS)
        while not stop.wait(1.0):
            try:
                with proc.oneshot():
                    times = proc.cpu_times()
                    mem = proc.memory_info()
                    io = proc.io_counters()
                    handles = proc.num_handles()
                    nthreads = proc.num_threads()
                threads = {t.id: t.user_time + t.system_time for t in proc.threads()}
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                return
            now = time.perf_counter()
            dt = max(now - last_t, 1e-3)
            cpu_now = times.user + times.system
            cores = psutil.cpu_percent(percpu=True)
            vm = psutil.virtual_memory()
            disk = psutil.disk_io_counters()
            mb = 1024.0 * 1024.0
            game_no, log_pos = games_started(out / 'game.log', log_pos, game_no)
            if last_cpu is not None:
                per = sorted(((v - last_threads.get(k, v)) * 100.0 / dt for k, v in threads.items()), reverse=True)
                top = (per + [0.0] * 4)[:4]
                w.writerow([f'{now - start:.1f}', f'{(cpu_now - last_cpu) * 100.0 / dt:.1f}'] + [f'{x:.1f}' for x in top] +
                           [sum(1 for x in per if x >= 50.0), f'{mem.wset / mb:.0f}', f'{mem.private / mb:.0f}', f'{(mem.num_page_faults - last_faults) / dt:.0f}',
                            f'{(io.read_bytes - last_io.read_bytes) / mb / dt:.2f}', f'{(io.write_bytes - last_io.write_bytes) / mb / dt:.2f}', handles, nthreads,
                            f'{sum(cores) / len(cores):.1f}', f'{max(cores):.1f}', f'{vm.available / mb:.0f}',
                            f'{(disk.read_bytes - last_disk.read_bytes) / mb / dt:.2f}', f'{(disk.write_bytes - last_disk.write_bytes) / mb / dt:.2f}', game_no])
            last_t, last_cpu, last_io, last_faults, last_disk, last_threads = now, cpu_now, io, mem.num_page_faults, disk, threads


def start_gpu_log(out):
    """nvidia-smi writing gpu.csv every 2 seconds, or None where there is no NVIDIA card."""
    smi = shutil.which('nvidia-smi') or r'C:\Windows\System32\nvidia-smi.exe'
    if not Path(smi).exists():
        return None, None
    f = open(out / 'gpu.csv', 'w', encoding='ascii', buffering=1)
    f.write('gpu_pct, memory_pct, memory_used_mb, temperature_c, clock_mhz, pstate\n')
    f.flush()
    p = subprocess.Popen([smi, '--query-gpu=utilization.gpu,utilization.memory,memory.used,temperature.gpu,clocks.gr,pstate', '--format=csv,noheader,nounits', '-l', '2'],
                         stdout=f, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    return p, f


def play(args, out, extra):
    env = dict(os.environ, MOHO64_PROFILE='1', MOHO64_PROFILE_HITCH=f'{args.hitch_ms:g}', MOHO64UI_LONG_FRAMES=f'{args.long_frame_ms:g}', MOHO64UI_BEAT_LOG='1', MOHO64_STATS='1')
    if args.lua_totals:
        env['MOHO64_PROFILE_LUATOTAL'] = str(out / LUA_TOTALS)
    cmd = [str(EXE), '--init', INIT] + ([] if args.no_window else ['--window']) + ['--log', str(out / 'game.log'), '--quiet', '--game-lua', str(SAMPLER)] + extra
    started = datetime.now()
    started_s = time.time()
    with open(out / 'stdout.txt', 'wb') as so, open(out / 'stderr.txt', 'wb') as se:
        proc = subprocess.Popen(cmd, cwd=str(REPO), env=env, stdout=so, stderr=se)
        try:
            import psutil
            psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)  # (after the start, so that the game does not inherit it)
        except Exception:
            pass
        stop = threading.Event()
        watcher = threading.Thread(target=sample_system, args=(proc.pid, out, stop), daemon=True)
        watcher.start()
        gpu, gpu_file = (None, None) if args.no_gpu else start_gpu_log(out)
        code = proc.wait()
        stop.set()
        watcher.join(5)
        if gpu:
            gpu.terminate()
            gpu.wait(5)
            gpu_file.close()
    exe = EXE.stat()
    info = {'started': started.isoformat(timespec='seconds'), 'ended': datetime.now().isoformat(timespec='seconds'), 'exit_code': code & 0xFFFFFFFF,
            'command': cmd, 'hitch_ms': args.hitch_ms, 'long_frame_ms': args.long_frame_ms,
            'exe_size': exe.st_size, 'exe_time': datetime.fromtimestamp(exe.st_mtime).isoformat(timespec='seconds')}
    # What this run was (whatever the exit code, a crash included): the build, the mods, the map and a copy of the replay.
    try:
        log_text = (out / 'game.log').read_text(encoding='utf-8', errors='replace')
    except OSError:
        log_text = ''
    info.update(run_record(log_text))
    info['exe_built'] = info['exe_time']
    # (the game names its replay file; it lies beside the preferences file, so --prefs moves it)
    named = R_REPLAY_FILE.findall(log_text)
    info['replay'] = archive_replay(out, source=Path(named[-1].strip()) if named else None, started=started_s)
    (out / 'run.json').write_text(json.dumps(info, indent=1), encoding='utf-8')


# ---- the run's record ----

# (core/build_stamp.h's stamp: "<commit>[-dirty], moho64ui, ..." from ui/build_ui.py, "<commit>[+changes], built ..."
# from tools/build_zig.py; before it, "<commit>[+dirty]". "unstamped build" names no commit)
R_BUILD = re.compile(r'moho64(?:ui)?: build ([0-9a-f]{7,40})([+-](?:dirty|changes))?(?=[,\s]|$)', re.M)
R_REPLAY_FILE = re.compile(r"moho64ui: this game's replay is (.+)$", re.M)
R_MOD = re.compile(r'\[(?:SIM|UI)\] "(.*)"\s+v\S+ \(([^)]+)\) by ')
R_BP_MOD = re.compile(r'^\S*\s+"(.*)"\s+v\S+ \(([^)]+)\) by ')  # (a line of "Active game mods for blueprint loading:")


def run_record(log_text):
    """The build (from the exe's 'moho64ui: build <sha>[-dirty], ...' line), the mods of the last 'Mod list set to:' (a replay
    or a game without the lobby has none: then those of the last 'Active game mods for blueprint loading:') and the
    map(s) played. A key the log does not have is None (an older exe, a replay with no mod list)."""
    rec = {'exe_commit': None, 'exe_dirty': None, 'mods': [], 'map': None}
    m = R_BUILD.search(log_text)
    if m:
        rec['exe_commit'], rec['exe_dirty'] = m.group(1), m.group(2) is not None
    mods, bp_mods, maps = [], [], []
    in_bp = False
    for line in log_text.splitlines():
        if in_bp:
            got = R_BP_MOD.search(line)
            if got:
                bp_mods.append({'name': got.group(1), 'uid': got.group(2)})
                continue
            in_bp = False
        if 'Mod list set to:' in line:
            mods = []
        elif 'Active game mods for blueprint loading:' in line:
            bp_mods, in_bp = [], True
        elif '] "' in line:
            got = R_MOD.search(line)
            if got:
                mods.append({'name': got.group(1), 'uid': got.group(2)})
        elif 'LAGWATCH game-start' in line:
            got = R_START.search(line)
            if got and got.group(1) not in maps:
                maps.append(got.group(1))
    rec['mods'] = mods or bp_mods
    rec['map'] = ', '.join(maps) if maps else None
    return rec


def archive_replay(out, source=None, started=0):
    """Copies the game's LastGame.SCFAReplay (`source`, the file the log names; else the newest under
    %LOCALAPPDATA%\\FA Remastered\\replays\\<profile>) into the run folder when it was written after `started` (an older
    one is an earlier game's). The original is only read. A copy already in the folder (a reused --out) is kept: the new
    one takes the next free name (<run>-2.SCFAReplay, ...). Returns the copy's file name, or None."""
    try:
        if source is None:
            found = sorted(REPLAYS.glob('*/LastGame.SCFAReplay'), key=lambda p: p.stat().st_mtime)
            if not found:
                return None
            source = found[-1]
        if source.stat().st_mtime <= started:
            return None
        name, n = f'{out.name}.SCFAReplay', 1
        while (out / name).exists():
            n += 1
            name = f'{out.name}-{n}.SCFAReplay'
        shutil.copy2(source, out / name)
        return name
    except OSError:
        return None


# ---- reading the log ----

R_START = re.compile(r'LAGWATCH game-start map=(.*) armies=(\d+)')
R_SAMPLE = re.compile(r'LAGWATCH sample wall=([\d.]+) sim=([\d.]+) rate=(\S+) asked=(\S+) paused=(\S+)')
R_BEAT = re.compile(r'beat (\d+) on its thread: ([\d.]+) ms \(sim ([\d.]+), picture ([\d.]+)\); next starts ([-\d.]+) ms early; held so far (\d+)')
R_LONG = re.compile(r"long frame (\d+) \(([\d.]+) s\): ([\d.]+) ms: before ([\d.]+), wait ([\d.]+), input ([\d.]+), scripts ([\d.]+), drawing ([\d.]+) \(recording ([\d.]+)\), host ([\d.]+), showing ([\d.]+) \(the world's picture ([\d.]+)\)(.*)")
R_WAIT = re.compile(r'waited ([\d.]+) ms for the beat at (.*)')
R_STATS = re.compile(r'moho64 stats tick (\d+): units (\d+) \(aircraft (\d+), flying (\d+), dying (\d+)\), created (\d+), projectiles (\d+); lua heap (\d+) KB')
R_HEAP_TRUE = re.compile(r'lua heap true (\d+) KB')
R_HEAP = re.compile(r'lua heap (\d+) KB')
R_GC600 = re.compile(r"moho64 stats tick (\d+): collector at the beat's end: longest ([\d.]+) ms \(last 600 beats\)")
GC_EMERGENCY_MS = 1000.0
R_PROFILE = re.compile(r'moho64 profile tick (\d+) (lua )?\(ms/tick\):(.*)')
R_HITCH = re.compile(r'profile hitch tick (\d+): ([\d.]+) ms; phases:(.*)')
R_SOURCE = re.compile(r'profile hitch tick (\d+) lua by source:(.*)')
R_SECTIONS = re.compile(r'profile hitch tick (\d+) engine sections:(.*)')
R_CALL = re.compile(r'profile hitch tick (\d+) call\s+([\d.]+) ms (.*)')
R_SERIAL = re.compile(r'profile hitch tick (\d+) serial share ([\d.]+)%')
R_MAXSP = re.compile(r'beat (\d+): our maxSP now: (-?\d+)')
R_PAIR = re.compile(r'(\S+) ([\d.]+)')
R_PHASE = re.compile(r'(\S+) ([\d.]+) \(lua ([\d.]+)\)')
R_ERROR = re.compile(r'attempt to|stack traceback|Error running|^warning:|^error:')
R_DUMP = re.compile(r'warning:(\s{2,}|\s*\}|\s*Source:)')  # (the lines of a table printed under a warning)
R_NOISE = re.compile(r'0x[0-9a-fA-F]+|\b\d+\b')
PARTS = ['before', 'wait', 'input', 'scripts', 'drawing', 'recording', 'host', 'showing', 'world']


def heap_mb(stats_line):
    """The sim's Lua heap in MB from a stats line: the 64-bit count ('lua heap true N KB', at the line's end) when the exe
    writes it, else the old 32-bit figure, which wraps at 4 GB."""
    m = R_HEAP_TRUE.search(stats_line) or R_HEAP.search(stats_line)
    return int(m.group(1)) / 1024.0 if m else 0.0


class Game:
    def __init__(self, name, armies):
        self.name, self.armies = name, armies
        self.samples, self.beats, self.stats, self.longs, self.waits, self.maxsp = [], [], [], [], [], []
        self.hitches = {}
        self.phases = []  # one dict per 1000-tick report: name -> ms/tick
        self.phases_lua = []
        self.errors = Counter()
        self.gc600 = []  # (stats tick, the longest single collection at a beat's end in the 600 beats to it, ms)


def read_log(path):
    menus = Game('(menus and loading)', 0)
    games, cur = [], menus
    crash, window = [], []
    if not path.exists():
        return menus, games, crash, window
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        for line in f:
            line = line.rstrip('\n')
            if 'LAGWATCH' in line:
                m = R_START.search(line)
                if m:
                    cur = Game(m.group(1), int(m.group(2)))
                    games.append(cur)
                    continue
                m = R_SAMPLE.search(line)
                if m:
                    cur.samples.append((float(m.group(1)), float(m.group(2)), m.group(3), m.group(4), m.group(5) == 'true'))
                continue
            m = R_BEAT.search(line)
            if m:
                cur.beats.append((int(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4)), int(m.group(6))))
                continue
            if 'long frame' in line:
                m = R_LONG.search(line)
                if m:
                    v = parse_long(m)
                    v['wall'] = cur.samples[-1][0] if cur.samples else None  # (the game's clock at its last sample)
                    cur.longs.append(v)
                    continue
            if 'for the beat at' in line:
                m = R_WAIT.search(line)
                if m:
                    cur.waits.append((float(m.group(1)), m.group(2)))
                    continue
            if 'moho64 stats tick' in line:
                m = R_STATS.search(line)
                if m:
                    cur.stats.append({'tick': int(m.group(1)), 'units': int(m.group(2)), 'air': int(m.group(3)), 'projectiles': int(m.group(7)), 'lua_kb': int(m.group(8)),
                                      'heap_mb': heap_mb(line), 'heap_true': R_HEAP_TRUE.search(line) is not None})
                    continue
                m = R_GC600.search(line)
                if m:
                    cur.gc600.append((int(m.group(1)), float(m.group(2))))
                continue
            if 'moho64 profile tick' in line:
                m = R_PROFILE.search(line)
                if m:
                    (cur.phases_lua if m.group(2) else cur.phases).append({k: float(v) for k, v in R_PAIR.findall(m.group(3))})
                continue
            if 'profile hitch tick' in line:
                parse_hitch(cur, line)
                continue
            if 'our maxSP now' in line:
                m = R_MAXSP.search(line)
                if m:
                    cur.maxsp.append((int(m.group(1)), int(m.group(2))))
                continue
            if 'crash:' in line:
                crash.append(line)
                continue
            if 'moho64ui: window:' in line:
                window.append(line.split('window:', 1)[1].strip())
                continue
            if R_ERROR.search(line) and not R_DUMP.match(line):
                cur.errors[R_NOISE.sub('#', line)[:220]] += 1
    return menus, games, crash, window


def parse_long(m):
    v = {'at_s': float(m.group(2)), 'ms': float(m.group(3))}
    for i, name in enumerate(PARTS):
        v[name] = float(m.group(4 + i))
    v['notes'] = []
    rest = m.group(13)
    if '; in it: ' in rest:
        # (names can hold commas of their own: an entry ends at a number followed by a comma or the line's end)
        v['notes'].extend((name, float(ms)) for name, ms in re.findall(r'(.+?) (\d+(?:\.\d+)?)(?:, |$)', rest.split('; in it: ', 1)[1]))
    if "the beats' thread" in rest:
        got = re.search(r"beats' thread ([\d.]+) ms", rest)
        if got:
            v['notes'].append(('Lua collection on the beats thread', float(got.group(1))))
    return v


def parse_hitch(game, line):
    m = R_HITCH.search(line)
    if m:
        game.hitches[int(m.group(1))] = {'ms': float(m.group(2)), 'phases': {k: (float(a), float(b)) for k, a, b in R_PHASE.findall(m.group(3))}, 'source': {}, 'sections': {}, 'calls': [], 'serial': None}
        return
    m = R_SOURCE.search(line)
    if m and int(m.group(1)) in game.hitches:
        game.hitches[int(m.group(1))]['source'] = {k: float(v) for k, v in R_PAIR.findall(m.group(2))}
        return
    m = R_SECTIONS.search(line)
    if m and int(m.group(1)) in game.hitches:
        for part in m.group(2).split(';'):
            got = re.match(r'\s*(.+?) x(\d+) ([\d.]+) ms', part)
            if got:
                game.hitches[int(m.group(1))]['sections'][got.group(1)] = float(got.group(3))
                if got.group(1) == 'Lua collections' and got.group(2) == '1':  # (one collection: its own time)
                    game.hitches[int(m.group(1))]['gc_one'] = float(got.group(3))
        return
    m = R_CALL.search(line)
    if m and int(m.group(1)) in game.hitches:
        game.hitches[int(m.group(1))]['calls'].append((float(m.group(2)), m.group(3)))
        return
    m = R_SERIAL.search(line)
    if m and int(m.group(1)) in game.hitches:
        game.hitches[int(m.group(1))]['serial'] = float(m.group(2))


# ---- the report ----

def at(values, share):
    s = sorted(values)
    return s[min(len(s) - 1, int(share * len(s)))] if s else 0.0


def mean(values):
    return sum(values) / len(values) if values else 0.0


def clock(seconds):
    seconds = int(seconds)
    return f'{seconds // 60}:{seconds % 60:02d}'


def read_csv(path):
    if not path.exists():
        return []
    with open(path, newline='', encoding='ascii') as f:
        return [{k: float(v) for k, v in row.items() if v} for row in csv.DictReader(f)]


def number(text):
    try:
        return float(text)
    except ValueError:
        return None


# ---- the card or the frame thread ----

GPU_EVERY_S = 2.0  # (nvidia-smi's -l 2, start_gpu_log)
STRETCH_S = 600.0
CARD_BUSY_PCT = 90.0  # the card's median use at or above this: the card held the frame rate
CARD_IDLE_PCT = 70.0  # under this, with long frames over LONG_FRAME_MS: the frame thread did
LONG_FRAME_MS = 33.0


def read_gpu(path):
    """gpu.csv as [{'t': seconds from the launch, 'util': the card's use, %}]. nvidia-smi writes a row every 2 s from
    its start (just after the game's launch) with no time of its own, so row i is at 2*i s; a row whose use is not a
    number ("[N/A]") is left out."""
    if not path.exists():
        return []
    rows = []
    with open(path, newline='', encoding='ascii', errors='replace') as f:
        reader = csv.reader(f, skipinitialspace=True)
        next(reader, None)
        for i, row in enumerate(reader):
            util = number(row[0]) if row else None
            if util is not None:
                rows.append({'t': i * GPU_EVERY_S, 'util': util})
    return rows


def stretch_numbers(gpu_rows, frame_rows, start_s, end_s):
    """(the card's median use or None, the median long frame in ms or None, how many long frames) in [start_s, end_s)."""
    util = [r['util'] for r in gpu_rows if start_s <= r['t'] < end_s]
    ms = [r['ms'] for r in frame_rows if start_s <= r['t'] < end_s]
    return (statistics.median(util) if util else None), (statistics.median(ms) if ms else None), len(ms)


def limit_verdict(gpu_rows, frame_rows, start_s, end_s):
    """What held the frame rate in [start_s, end_s): "card" when the card's median use is 90% or more; "frame thread"
    when it is under 70% and the median long frame is over 33 ms; else "neither" (no card samples in it included)."""
    util, ms, _ = stretch_numbers(gpu_rows, frame_rows, start_s, end_s)
    if util is None:
        return 'neither'
    if util >= CARD_BUSY_PCT:
        return 'card'
    if util < CARD_IDLE_PCT and ms is not None and ms > LONG_FRAME_MS:
        return 'frame thread'
    return 'neither'


def frame_rows(game):
    """The game's long frames as [{'t', 'ms', 'showing'}] on the game's clock (real seconds from its start). A long
    frame's time is the window's clock, which starts some seconds after the launch; it is moved to the game's by the
    median gap between a frame's time and the game's last sample before it (to within the samples' second)."""
    gaps = [f['at_s'] - f['wall'] for f in game.longs if f.get('wall') is not None]
    if not gaps:
        return []
    off = statistics.median(gaps)
    return [{'t': f['at_s'] - off, 'ms': f['ms'], 'showing': f['showing']} for f in game.longs]


def verdict_lines(game, gpu, start_s):
    """One verdict per 10 minutes of real time from the game's start to its last sample. start_s: the game's start
    on the launch's clock (gpu.csv's)."""
    if not gpu or not game.samples:
        return []
    end = game.samples[-1][0]
    cards = [{'t': r['t'] - start_s, 'util': r['util']} for r in gpu]
    frames = frame_rows(game)
    lines = ['### Card or frame thread, per 10 minutes\n',
             f'Real time from the game\'s start. **card**: the card\'s median use {CARD_BUSY_PCT:.0f}% or more; **frame thread**: '
             f'under {CARD_IDLE_PCT:.0f}% with the median long frame over {LONG_FRAME_MS:.0f} ms; else neither. '
             'Card use is nvidia-smi\'s busy %, not saturation.\n']
    a = 0.0
    while a < end:
        b = min(a + STRETCH_S, end)
        util, ms, n = stretch_numbers(cards, frames, a, b)
        verdict = limit_verdict(cards, frames, a, b)
        util_text = f'{util:.0f}%' if util is not None else 'no samples'
        ms_text = f', median {ms:.0f} ms' if ms is not None else ''
        lines.append(f'- {clock(a)}-{clock(b)}: **{verdict}** (card use median {util_text}; {n} long frame{"" if n == 1 else "s"}{ms_text})')
        a += STRETCH_S
    lines.append('')
    return lines


# ---- the script owners (with --lua-totals) ----

LUA_TOTALS = 'lua_totals.txt'
BENCH = str(REPO / 'tools' / 'bench')  # (heavy.py's folder: put on sys.path once, at the first owner table)


def script_owner_lines(out, ticks):
    """The Lua self time per owner (M28, TvG, BlackOps, Total Mayhem, other mods, FAF base) from the run's totals
    file, by tools/bench/heavy.py's owners (a mod's hooks placed by the log's "Hooked" lines). [] without the file."""
    path = out / LUA_TOTALS
    if not path.exists():
        return []
    try:
        if BENCH not in sys.path:
            sys.path.insert(0, BENCH)
        import heavy
        head, _, ranges, owners = heavy.owner_totals(path, out / 'game.log')
        order = list(heavy.OWNER_ORDER)
    except Exception as e:  # noqa: BLE001 (the summary's other sections must not be lost to this one)
        return [f'script owners: unavailable ({type(e).__name__}: {e})', '']
    all_ms = sum(owners.values()) or 1.0
    lines = [f'## Script owners ({LUA_TOTALS})\n',
             f'{head}. Self time, which adds up to the sampled Lua; '
             f'{f"ms/beat over the {ticks} ticks played" if ticks else "no ms/beat (no game ticks in the log)"}. A mod\'s hooks '
             f'count as the mod\'s ({len(ranges)} hooked files placed by the log\'s "Hooked" lines).\n',
             '| Owner | Self s | Share | ms/beat |', '|---|---|---|---|']
    for o in order:
        per = f'{owners[o] / ticks:.3f}' if ticks else '-'
        lines.append(f'| {o} | {owners[o] / 1000:.2f} | {100 * owners[o] / all_ms:.0f}% | {per} |')
    lines.append('')
    return lines


def speed_rows(game):
    """Five-second stretches, paused ones left out: (game seconds at the end, real seconds, speed reached, speed asked, speed the pace was set to).
    Five seconds because a one-second sample can be off by a whole beat. Rates are the game's log scale: 10^(rate / 10) times normal."""
    def factor(text):
        rate = number(text)
        return None if rate is None else 10.0 ** (rate / 10.0)
    rows = []
    for i in range(0, len(game.samples) - 5, 5):
        a, b = game.samples[i], game.samples[i + 5]
        dw, ds = b[0] - a[0], b[1] - a[1]
        if dw <= 0 or any(s[4] for s in game.samples[i:i + 6]):
            continue
        rows.append((b[1], dw, ds / dw, factor(b[3]), factor(b[2])))
    return rows


def rows_of_game(n, game, system):
    """The hardware rows of game n: from the second its start showed in the log, for as long as its clock ran. All of them if that cannot be matched."""
    rows = [r for r in system if r.get('game_no') == n]
    if not rows or not game.samples:
        return rows or system
    last = rows[0]['elapsed_s'] + game.samples[-1][0] - game.samples[0][0] + 2
    return [r for r in rows if r['elapsed_s'] <= last]


def write_game(n, game, system, hitch_ms, gpu=None):
    lines = []
    finding = []
    speeds = speed_rows(game)
    play_s = sum(r[1] for r in speeds)
    beat_ms = [b[2] for b in game.beats]
    lines.append(f'## Game {n}: {game.name} ({game.armies} armies)\n')
    behind_s = 0.0
    if speeds:
        reached = sum(r[2] * r[1] for r in speeds) / play_s if play_s else 0
        behind = [r for r in speeds if r[3] is not None and r[2] < 0.93 * r[3]]
        behind_s = sum(r[1] for r in behind)
        asked = Counter(round(r[3], 2) for r in speeds if r[3] is not None).most_common(1)
        asked_text = f' Speed asked for most of the game: {asked[0][0]:.2f}x.' if asked else ''
        lines.append(f'- Played {clock(play_s)} of real time, reached game time {clock(game.samples[-1][1])}. Average speed reached: {reached:.2f}x.{asked_text}')
        if behind:
            first = behind[0]
            lines.append(f'- **Ran below the asked speed for {behind_s:.0f} s ({100 * behind_s / play_s:.0f}% of play), first at game time {clock(first[0])}.**')
            finding.append((behind_s, f'Game {n}: ran below the asked speed for {behind_s:.0f} s ({100 * behind_s / play_s:.0f}% of play), first at game time {clock(first[0])}.'))
        else:
            lines.append('- Never ran below the asked speed.')
    if beat_ms:
        over = sum(1 for x in beat_ms if x > hitch_ms)
        lines.append(f'- Sim beat time (ms): mean {mean(beat_ms):.1f}, p50 {at(beat_ms, .5):.1f}, p95 {at(beat_ms, .95):.1f}, p99 {at(beat_ms, .99):.1f}, max {max(beat_ms):.1f}; {over} of {len(beat_ms)} beats over {hitch_ms:g} ms.')
        held = game.beats[-1][4]
        lines.append(f'- Frames that showed a held picture (the beat was late): {held}.')
    lines.append('')

    # Game minute by minute: what it held against what a beat cost.
    if game.stats:
        lines.append('### Load over time\n')
        lines.append('| Game time | Units | Aircraft | Projectiles | Lua heap MB | Beat mean ms | Beat p95 ms | Speed reached |')
        lines.append('|---|---|---|---|---|---|---|---|')
        step = max(1, len(game.stats) // 24)
        for i, s in enumerate(game.stats):
            if i % step and i != len(game.stats) - 1:
                continue
            lo, hi = s['tick'] - 600, s['tick']
            b = [x[2] for x in game.beats if lo < x[0] <= hi]
            sp = [r for r in speeds if lo / 10.0 < r[0] <= hi / 10.0]
            reached = sum(r[2] * r[1] for r in sp) / sum(r[1] for r in sp) if sp else 0
            lines.append(f'| {clock(s["tick"] / 10)} | {s["units"]} | {s["air"]} | {s["projectiles"]} | {s["heap_mb"]:.0f} | {mean(b):.1f} | {at(b, .95):.1f} | {reached:.2f}x |')
        lines.append('')
        peak = max(game.stats, key=lambda s: s['heap_mb'])
        if peak['heap_true']:
            lines.append(f'Lua heap peak (true, 64-bit count): {peak["heap_mb"]:.0f} MB at game time {clock(peak["tick"] / 10)}.\n')
        else:
            lines.append(f'Lua heap peak: {peak["heap_mb"]:.0f} MB at game time {clock(peak["tick"] / 10)} (an older exe: its count wraps at 4 GB).\n')

    # Single Lua collections over a second: from the slow beats' reports (one collection in the beat), else from the
    # stats line's longest collection of its 600 beats.
    emergencies = [(t, h['gc_one'], 'in that beat') for t, h in game.hitches.items() if h.get('gc_one', 0) > GC_EMERGENCY_MS]
    for t, ms in game.gc600:
        if ms > GC_EMERGENCY_MS and not any(t - 600 < e[0] <= t for e in emergencies):
            emergencies.append((t, ms, 'the longest in the 600 beats up to that tick'))
    if emergencies:
        lines.append('### Collector emergencies\n')
        lines.extend(f'- Tick {t} (game time {clock(t / 10)}): one Lua collection of {ms:.0f} ms ({where}).' for t, ms, where in sorted(emergencies))
        lines.append('')
        worst = max(emergencies, key=lambda e: e[1])
        finding.append((worst[1] / 1000, f'Game {n}: {len(emergencies)} Lua collection(s) over {GC_EMERGENCY_MS:.0f} ms, the worst {worst[1]:.0f} ms at tick {worst[0]}.'))

    # Where the sim's time goes, from the 1000-tick reports.
    if game.phases:
        totals = defaultdict(float)
        for p in game.phases:
            for k, v in p.items():
                totals[k] += v
        lua_totals = defaultdict(float)
        for p in game.phases_lua:
            for k, v in p.items():
                lua_totals[k] += v
        count = len(game.phases)
        all_ms = sum(totals.values()) / count
        lua_ms = sum(lua_totals.values()) / count if lua_totals else 0
        lines.append(f'### Where a sim beat goes (average over the game: {all_ms:.1f} ms/beat, Lua {lua_ms:.1f})\n')
        lines.append('| Phase | ms/beat | Lua ms/beat | Share |')
        lines.append('|---|---|---|---|')
        ranked = sorted(totals.items(), key=lambda kv: -kv[1])
        for k, v in ranked[:10]:
            lines.append(f'| {k} | {v / count:.2f} | {lua_totals.get(k, 0) / count:.2f} | {100 * v / count / max(all_ms, 1e-6):.0f}% |')
        lines.append('')
        if ranked and all_ms >= 10:
            finding.append((all_ms * 0.5, f'Game {n}: biggest sim phase is {ranked[0][0]} ({ranked[0][1] / count:.1f} of {all_ms:.1f} ms per beat). The threads phase is the Lua script threads (AI and unit scripts); the "Lua ms" column counts only timed calls and misses them.'))

    # The beats that went over.
    if game.hitches:
        phases, source, sections, calls = defaultdict(float), defaultdict(float), defaultdict(float), Counter()
        for h in game.hitches.values():
            for k, (ms, _) in h['phases'].items():
                phases[k] += ms
            for k, v in h['source'].items():
                source[k] += v
            for k, v in h['sections'].items():
                sections[k] += v
            for ms, text in h['calls']:
                calls[R_NOISE.sub('#', text)[:120]] += ms
        lines.append(f'### {len(game.hitches)} slow beats (over {hitch_ms:g} ms)\n')
        lines.append('Worst:\n')
        lines.append('| Tick | Game time | ms | Top phases | Serial share |')
        lines.append('|---|---|---|---|---|')
        for tick, h in sorted(game.hitches.items(), key=lambda kv: -kv[1]['ms'])[:8]:
            top = sorted(h['phases'].items(), key=lambda kv: -kv[1][0])[:3]
            serial = f'{h["serial"]:.0f}%' if h['serial'] is not None else '-'
            lines.append(f'| {tick} | {clock(tick / 10)} | {h["ms"]:.0f} | ' + ', '.join(f'{k} {v[0]:.0f} (Lua {v[1]:.0f})' for k, v in top) + f' | {serial} |')
        lines.append('')
        total = sum(h['ms'] for h in game.hitches.values())
        lines.append(f'Time inside them by phase ({total / 1000:.1f} s in all): ' + ', '.join(f'{k} {v / 1000:.2f} s' for k, v in sorted(phases.items(), key=lambda kv: -kv[1])[:8]) + '\n')
        if source:
            lines.append('Lua inside them by source: ' + ', '.join(f'{k} {v / 1000:.2f} s' for k, v in sorted(source.items(), key=lambda kv: -kv[1])[:8]) + '\n')
        if sections:
            lines.append('Engine sections: ' + ', '.join(f'{k} {v:.0f} ms' for k, v in sorted(sections.items(), key=lambda kv: -kv[1])[:8]) + '\n')
        if calls:
            lines.append('Longest Lua calls added up:\n')
            lines.extend(f'- {ms:.0f} ms: `{text}`' for text, ms in calls.most_common(12))
            lines.append('')
        worst_source = max(source.items(), key=lambda kv: kv[1]) if source else None
        extra = f'; the largest source inside them is {worst_source[0]}' if worst_source else ''
        finding.append((total / 1000, f'Game {n}: {len(game.hitches)} beats over {hitch_ms:g} ms, {total / 1000:.1f} s in all{extra}.'))

    # Frames.
    if game.longs:
        parts = defaultdict(float)
        notes = Counter()
        for f in game.longs:
            for name in PARTS:
                parts[name] += f[name]
            for name, ms in f['notes']:
                notes[name] += ms
        worst = max(f['ms'] for f in game.longs)
        total = sum(f['ms'] for f in game.longs)
        lines.append(f'### {len(game.longs)} long frames (stutter): worst {worst:.0f} ms\n')
        lines.append('Time in them by part: ' + ', '.join(f'{k} {v / 1000:.2f} s' for k, v in sorted(parts.items(), key=lambda kv: -kv[1])[:6]) + '\n')
        if notes:
            lines.append('What ran long in them: ' + ', '.join(f'{k} {v:.0f} ms' for k, v in notes.most_common(10)) + '\n')
        top_part = max(parts.items(), key=lambda kv: kv[1])
        finding.append((total / 1000 * 0.5, f'Game {n}: {len(game.longs)} long frames (worst {worst:.0f} ms), mostly {top_part[0]}{" / " + notes.most_common(1)[0][0] if notes else ""}.'))
    # The card or the frame thread, per 10 minutes (the game's start on gpu.csv's clock: its first row in system.csv).
    started = [r['elapsed_s'] for r in system if r.get('game_no') == n]
    if gpu and started:
        lines.extend(verdict_lines(game, gpu, started[0]))
    if game.waits:
        where = Counter()
        for ms, text in game.waits:
            where[R_NOISE.sub('#', text)[:100]] += ms
        total = sum(ms for ms, _ in game.waits)
        lines.append(f'### The interface waited on the sim {len(game.waits)} times, {total / 1000:.2f} s in all\n')
        lines.extend(f'- {ms:.0f} ms at `{text}`' for text, ms in where.most_common(8))
        lines.append('')
        if total > 500:
            finding.append((total / 1000, f'Game {n}: the interface blocked on the sim for {total / 1000:.1f} s ({where.most_common(1)[0][0]} the most).'))

    # Hardware during this game.
    rows = rows_of_game(n, game, system)
    if rows:
        lines.append('### Hardware during this game\n')
        def col(name):
            return [r[name] for r in rows if name in r]
        top1 = col('thread1_pct')
        pinned = sum(1 for x in top1 if x >= 90)
        lines.append(f'- Busiest thread (100 = one full core): p50 {at(top1, .5):.0f}, p95 {at(top1, .95):.0f}, max {max(top1):.0f}; at 90 or more for {pinned} of {len(top1)} s.')
        lines.append(f'- Whole game: p50 {at(col("game_cpu_pct"), .5):.0f}% of one core, p95 {at(col("game_cpu_pct"), .95):.0f}%; threads over half a core p95 {at(col("threads_over_50pct"), .95):.0f}. PC overall p95 {at(col("system_cpu_pct"), .95):.0f}%, busiest core p95 {at(col("busiest_core_pct"), .95):.0f}%.')
        lines.append(f'- Memory: private peak {max(col("private_mb")) / 1024:.2f} GB, working set peak {max(col("working_set_mb")) / 1024:.2f} GB, PC memory free at lowest {min(col("available_mb")) / 1024:.1f} GB. Page faults p95 {at(col("page_faults_per_s"), .95):.0f}/s.')
        lines.append(f'- Disk: game read p95 {at(col("read_mb_s"), .95):.1f} MB/s, write p95 {at(col("write_mb_s"), .95):.1f}; whole PC read p95 {at(col("disk_read_mb_s"), .95):.1f}, write p95 {at(col("disk_write_mb_s"), .95):.1f}.')
        lines.append('')
        if behind_s and top1 and pinned / len(top1) >= 0.2:
            finding.append((pinned, f'Game {n}: while it ran behind, a thread was at 90% or more of a core for {pinned} of {len(top1)} s.'))
    if game.errors:
        lines.append(f'### Script errors and warnings ({sum(game.errors.values())})\n')
        lines.extend(f'- x{count}: `{text}`' for text, count in sorted(game.errors.items(), key=lambda kv: (kv[0].startswith('warning'), -kv[1]))[:12])
        lines.append('')
    return lines, finding


def summarize(out):
    info = {}
    if (out / 'run.json').exists():
        info = json.loads((out / 'run.json').read_text(encoding='utf-8'))
    hitch = float(info.get('hitch_ms', 100))
    menus, games, crash, window = read_log(out / 'game.log')
    system = read_csv(out / 'system.csv')
    gpu = read_gpu(out / 'gpu.csv')
    code = info.get('exit_code')
    name = EXIT_NAMES.get(code, f'exit code {code:#x}') if code is not None else 'not recorded'
    head = ['# Lag Watch summary\n']
    if info.get('started'):
        when = datetime.fromisoformat(info['started']).strftime('%b %d, %Y, %I:%M %p').replace(' 0', ' ')
        end = datetime.fromisoformat(info['ended'])
        head.append(f'Started {when}, ran {clock((end - datetime.fromisoformat(info["started"])).total_seconds())}. **How it ended: {name}.**\n')
    if 'exe_commit' in info:
        build = f'{info["exe_commit"]}{"+dirty" if info.get("exe_dirty") else ""}' if info['exe_commit'] else 'not logged'
        head.append(f'Build {build}; map {info.get("map") or "-"}; {len(info.get("mods") or [])} mods; replay: {info.get("replay") or "none"}.\n')
    if crash:
        head.append('Crash lines from the log:\n')
        head.extend(f'    {c}' for c in crash[:30])
        head.append('')
    body, findings = [], []
    for i, g in enumerate(games, 1):
        lines, f = write_game(i, g, system, hitch, gpu)
        body.extend(lines)
        findings.extend(f)
    head.append('## What to look at first\n')
    if code not in (None, 0):
        head.append(f'1. **The game ended abnormally: {name}.**')
    start = 2 if code not in (None, 0) else 1
    if findings:
        for i, (_, text) in enumerate(sorted(findings, key=lambda kv: -kv[0])[:8], start):
            head.append(f'{i}. {text}')
    elif not games:
        head.append('No game was started in this run.')
    else:
        head.append('Nothing went over the limits in this run.')
    head.append('')
    tail = []
    if window:
        tail.append('## The whole run\n')
        tail.extend(f'- {w}' for w in window)
        tail.append('')
    if menus.errors:
        tail.append(f'## Script errors in the menus and loading ({sum(menus.errors.values())})\n')
        tail.extend(f'- x{count}: `{text}`' for text, count in menus.errors.most_common(8))
        tail.append('')
    tail.extend(script_owner_lines(out, sum(int(round(g.samples[-1][1] * 10)) for g in games if g.samples)))
    (out / 'summary.md').write_text('\n'.join(head + body + tail) + '\n', encoding='utf-8')


def main():
    ap = argparse.ArgumentParser(description='Plays FA Remastered with timing logs on and reports what slowed it down.')
    ap.add_argument('--hitch-ms', type=float, default=100.0, help='a sim beat longer than this gets a full breakdown (default 100)')
    ap.add_argument('--long-frame-ms', type=float, default=33.0, help='a frame longer than this is logged (default 33)')
    ap.add_argument('--lua-totals', action='store_true', help='also write per-function Lua totals (adds cost)')
    ap.add_argument('--no-gpu', action='store_true', help='skip the GPU log')
    ap.add_argument('--no-window', action='store_true', help='run without showing a window (for tests with --frames)')
    ap.add_argument('--out', help='folder for this run (default: a new one under %%LOCALAPPDATA%%\\FA Remastered\\lagwatch)')
    ap.add_argument('--summarize', metavar='FOLDER', help="write a finished run's summary.md again")
    ap.add_argument('game_args', nargs=argparse.REMAINDER, help='after --: more arguments for the game')
    args = ap.parse_args()
    if args.summarize:
        summarize(Path(args.summarize))
        return 0
    out = Path(args.out) if args.out else HOME / datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
    out.mkdir(parents=True, exist_ok=True)
    extra = args.game_args[1:] if args.game_args[:1] == ['--'] else args.game_args
    play(args, out, extra)
    summarize(out)
    if not args.out:
        shutil.copyfile(out / 'summary.md', HOME / 'latest_summary.md')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        HOME.mkdir(parents=True, exist_ok=True)
        (HOME / 'lagwatch_error.txt').write_text(traceback.format_exc(), encoding='utf-8')
        raise
