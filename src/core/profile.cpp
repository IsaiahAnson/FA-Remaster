// MOHO64_PROFILE: Lua time at the Lua API's entry points, and the peak working set; MOHO64_PROFILE_HITCH: the beat
// breakdown. See profile.h.
#include "core/profile.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <thread>
#include <utility>
#include <vector>

#include "script/lua.hpp"

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <psapi.h>
#else
#include <sys/resource.h>
#endif

extern "C" {
extern void (*lua_gpg_prof_enter)(lua_State* L, int kind);
extern void (*lua_gpg_prof_exit)(lua_State* L);
extern void (*lua_gpg_prof_gc)(lua_State* L, int end);
}

namespace moho::prof {

namespace {
using Clock = std::chrono::steady_clock;

// ---- MOHO64_PROFILE_LUATOTAL=<file> (with MOHO64_PROFILE): the whole run's Lua by function (measuring only) ----
// MOHO64_PROFILE_LUATOTAL_MODE=time (default): a count hook every MOHO64_PROFILE_LUATOTAL_N (default 2000) VM
// instructions; the wall time since the previous sample (or since Lua was entered) is given to the running Lua function
// (self: it includes the engine functions it called in between) and to every function on the stack once (total).
// MOHO64_PROFILE_LUATOTAL_MODE=calls: a call hook counting the calls of every Lua and C function. Written at the end of
// the run and every 3000 beats. The sim's Lua only.
struct TotKey {
  const void* src;
  int line;
  bool operator<(const TotKey& o) const { return src != o.src ? src < o.src : line < o.line; }
};
struct TotVal {
  double self = 0, incl = 0;
  uint64_t samples = 0, calls = 0;
  std::string name;
};

// The Lua timer's counts of one kind of Lua state. Two: g_sim, the sim's state and its threads (the global state,
// lua_gpg_global, of the state InstallLuaTimer registered), counted on the sim's thread only (g_owner,
// AdoptSimThread); and g_ui, every other state (the interface's, a loading thread's rules state), its time only; a
// sim registered as not timed (g_skipG: the replay timeline's scan) is in neither. Those run on more than one
// thread (the window's, the loading thread), so g_ui is one per thread and only its total is shared (g_uiNs).
// (Until 2026-11-25 there was one set of counts, bound to the thread that made the Sim: in moho64ui the beats run on
// another thread, so the sim's script time went uncounted, and the interface's NextSource / NextLabel and collections
// were written into the counts from the window's thread.)
struct State {
  int depth = 0;  // outermost Lua calls running now (0 or 1: the nested ones count inside)
  int next = -1;  // NextSource's
  int source = kEngine;
  Clock::time_point t0;
  double sinceTake = 0;
  double bySource[kSources] = {};
  // the beat breakdown's counts for the beat that runs (TakeBeatReport clears them)
  double beatBySource[kSources] = {};
  std::vector<std::pair<double, std::string>> beatCalls;  // (ms, name) of the calls that took 0.2 ms or more
  std::string nextLabel, curLabel;
  double gcT0 = 0;  // the running collection's start
  // MOHO64_PROFILE_LUATOTAL
  double totLastT = 0;  // the time of the last sample or Lua entry
  std::map<TotKey, TotVal> tot;
  std::map<std::pair<const TotVal*, const TotVal*>, double> totEdges;  // (caller, callee): the time with that call on the stack
  double totSampledMs = 0;
  uint64_t totSamples = 0;
};
State g_sim;
thread_local State g_ui;
std::atomic<long long> g_uiNs{0};  // every thread's g_ui: the outermost Lua time, in ns
// The registered sims, by their global state (lua_gpg_global): only compared, never read through, as another thread
// may close that state right after a hook loaded the key (~Sim forgets it first, then closes it).
std::atomic<void*> g_simG{nullptr};   // the timed sim (the first registered while none is)
std::atomic<void*> g_skipG{nullptr};  // a sim whose Lua is not timed at all (the replay timeline's scan)
std::atomic<std::thread::id> g_owner;

double g_secMs[kSecs] = {};  // the beat breakdown's engine sections (the sim's)
int g_secN[kSecs] = {};
std::map<std::string, int> g_samples;  // MOHO64_PROFILE_LUASAMPLE: per function, the samples it was on the stack for
int g_sampleTotal = 0;
std::map<lua_State*, std::vector<std::pair<double, std::string>>> g_callStacks;  // MOHO64_PROFILE_LUACALLS
std::map<std::string, std::pair<double, int>> g_fnTime;  // per function: inclusive ms, calls

bool IsSim(lua_State* L) {
  void* g = g_simG.load(std::memory_order_acquire);
  return g && lua_gpg_global(L) == g;
}
// The counts a Lua call of L goes to: g_sim for the sim's state on the sim's thread, none for the sim's state on
// another thread, this thread's g_ui for any other state.
bool OnSimThread() { return std::this_thread::get_id() == g_owner.load(std::memory_order_relaxed); }
bool IsSkipped(lua_State* L) {
  void* g = g_skipG.load(std::memory_order_acquire);
  return g && lua_gpg_global(L) == g;
}
State* Pick(lua_State* L) {
  if (!IsSim(L)) return IsSkipped(L) ? nullptr : &g_ui;
  return OnSimThread() ? &g_sim : nullptr;
}

void Enter(lua_State* L, int kind) {
  State* s = Pick(L);
  if (!s || s->depth++ != 0) return;
  s->t0 = Clock::now();
  if (s != &g_sim) return;
  s->source = s->next >= 0 ? s->next : (kind == 1 ? kThreadOther : kEngine);
  s->next = -1;
  if (Hitch()) {
    s->curLabel.swap(s->nextLabel);
    s->nextLabel.clear();
  }
  s->totLastT = NowMs();  // (MOHO64_PROFILE_LUATOTAL: the time before this entry is not Lua's)
}

void Exit(lua_State* L) {
  State* s = Pick(L);
  if (!s || s->depth == 0 || --s->depth != 0) return;
  const auto dt = Clock::now() - s->t0;
  if (s != &g_sim) {
    g_uiNs.fetch_add(std::chrono::duration_cast<std::chrono::nanoseconds>(dt).count(), std::memory_order_relaxed);
    return;
  }
  const double ms = std::chrono::duration<double, std::milli>(dt).count();
  s->sinceTake += ms;
  s->bySource[s->source] += ms;
  if (Hitch()) {
    s->beatBySource[s->source] += ms;
    if (ms >= 0.2) s->beatCalls.emplace_back(ms, s->curLabel.empty() ? std::string(SourceName(s->source)) : s->curLabel);
  }
}

void GcHook(lua_State* L, int end) {
  State* s = Pick(L);
  if (!s) return;
  if (!end) {
    s->gcT0 = NowMs();
    return;
  }
  if (s == &g_sim) AddSection(kSecLuaGC, NowMs() - s->gcT0);  // (another state's collections are not the beat's)
}

void SampleHook(lua_State* L, lua_Debug* ar) {
  if (ar->event != LUA_HOOKCOUNT) return;
  ++g_sampleTotal;
  std::vector<std::string> seen;  // (a function counts once per sample, however deep it recurses)
  lua_Debug d;
  for (int lv = 0; lv < 40 && lua_getstack(L, lv, &d); ++lv) {
    if (!lua_getinfo(L, "S", &d) || !d.source || d.what[0] == 'C') continue;
    std::string k = std::string(d.short_src) + ":" + std::to_string(d.linedefined);
    if (std::find(seen.begin(), seen.end(), k) != seen.end()) continue;
    seen.push_back(k);
    ++g_samples[k];
  }
}

void CallHook(lua_State* L, lua_Debug* ar) {
  auto& st = g_callStacks[L];
  if (ar->event == LUA_HOOKCALL) {
    lua_getinfo(L, "Sn", ar);
    std::string k = ar->what && ar->what[0] == 'C'
                        ? std::string("C ") + (ar->name ? ar->name : "?")
                        : std::string(ar->name ? ar->name : "?") + " " + ar->short_src + ":" + std::to_string(ar->linedefined);
    st.emplace_back(NowMs(), std::move(k));
    return;
  }
  if ((ar->event == LUA_HOOKRET || ar->event == LUA_HOOKTAILRET) && !st.empty()) {
    auto& e = g_fnTime[st.back().second];
    e.first += NowMs() - st.back().first;
    ++e.second;
    st.pop_back();
  }
}

const char* TotFile() {
  static const char* f = On() ? std::getenv("MOHO64_PROFILE_LUATOTAL") : nullptr;
  return f;
}
bool TotCalls() {
  static const bool c = std::getenv("MOHO64_PROFILE_LUATOTAL_MODE") && std::string(std::getenv("MOHO64_PROFILE_LUATOTAL_MODE")) == "calls";
  return c;
}
TotVal& TotEntry(lua_State* L, lua_Debug* d, bool needInfo) {
  if (needInfo) lua_getinfo(L, "S", d);
  TotKey k{d->source, d->linedefined};
  if (d->what && d->what[0] == 'C') {  // C functions: by their pointer
    lua_getinfo(L, "f", d);
    k = TotKey{reinterpret_cast<const void*>(lua_tocfunction(L, -1)), -1};
    lua_pop(L, 1);
  }
  TotVal& v = g_sim.tot[k];
  if (v.name.empty()) {
    lua_getinfo(L, "n", d);
    v.name = std::string(d->name ? d->name : "?") + " " + (k.line == -1 ? std::string("[C]") : std::string(d->short_src) + ":" + std::to_string(d->linedefined));
  }
  return v;
}
void TotHook(lua_State* L, lua_Debug* ar) {
  if (Pick(L) != &g_sim) return;
  if (ar->event == LUA_HOOKCALL) {
    ++TotEntry(L, ar, true).calls;
    return;
  }
  if (ar->event != LUA_HOOKCOUNT) return;
  const double now = NowMs();
  double dt = now - g_sim.totLastT;
  g_sim.totLastT = now;
  if (dt < 0 || dt > 100) dt = 0;  // (a gap with no Lua: not counted)
  g_sim.totSampledMs += dt;
  ++g_sim.totSamples;
  std::vector<TotVal*> seen;
  std::vector<std::pair<const TotVal*, const TotVal*>> seenEdges;
  lua_Debug d;
  bool first = true;
  TotVal* callee = nullptr;
  for (int lv = 0; lv < 60 && lua_getstack(L, lv, &d); ++lv) {
    lua_getinfo(L, "S", &d);
    if (d.what && d.what[0] == 'C') continue;
    TotVal& v = TotEntry(L, &d, false);
    if (first) {
      v.self += dt;
      ++v.samples;
      first = false;
    }
    if (std::find(seen.begin(), seen.end(), &v) == seen.end()) {
      seen.push_back(&v);
      v.incl += dt;
    }
    if (callee) {
      const std::pair<const TotVal*, const TotVal*> e{&v, callee};
      if (std::find(seenEdges.begin(), seenEdges.end(), e) == seenEdges.end()) {
        seenEdges.push_back(e);
        g_sim.totEdges[e] += dt;
      }
    }
    callee = &v;
  }
}
}  // namespace

void DumpLuaTotals() {
  if (!TotFile() || g_sim.tot.empty()) return;
  FILE* f = std::fopen(TotFile(), "w");
  if (!f) return;
  std::vector<const TotVal*> v;
  for (auto& [k, e] : g_sim.tot) v.push_back(&e);
  std::stable_sort(v.begin(), v.end(), [](const TotVal* a, const TotVal* b) { return a->self != b->self ? a->self > b->self : a->calls > b->calls; });
  std::fprintf(f, "# mode %s; samples %llu, sampled %.1f s of Lua\n# self_ms\ttotal_ms\tsamples\tcalls\tfunction\n",
               TotCalls() ? "calls" : "time", static_cast<unsigned long long>(g_sim.totSamples), g_sim.totSampledMs / 1000.0);
  for (const TotVal* e : v)
    std::fprintf(f, "%.1f\t%.1f\t%llu\t%llu\t%s\n", e->self, e->incl, static_cast<unsigned long long>(e->samples),
                 static_cast<unsigned long long>(e->calls), e->name.c_str());
  std::fprintf(f, "# edges: caller -> callee, ms with that call on the stack (top 5000)\n");
  std::vector<std::pair<double, std::pair<const TotVal*, const TotVal*>>> ev;
  for (auto& [k, ms] : g_sim.totEdges) ev.emplace_back(ms, k);
  std::stable_sort(ev.begin(), ev.end(), [](const auto& a, const auto& b) { return a.first > b.first; });
  for (size_t i = 0; i < ev.size() && i < 5000; ++i)
    std::fprintf(f, "E\t%.1f\t%s\t->\t%s\n", ev[i].first, ev[i].second.first->name.c_str(), ev[i].second.second->name.c_str());
  std::fclose(f);
}


bool On() {
  static const bool on = std::getenv("MOHO64_PROFILE") != nullptr;
  return on;
}

const char* SourceName(int s) {
  static const char* const names[kSources] = {"threads-ai", "threads-unit", "threads-other", "calls-unit",
                                              "calls-projectile", "calls-weapon", "calls-brain", "calls-entity",
                                              "calls-other", "sim-callbacks", "engine"};
  return s >= 0 && s < kSources ? names[s] : "?";
}

bool InstallLuaTimer(lua_State* simMain, bool timed) {
  if (!On() || !simMain) return false;
  void* g = lua_gpg_global(simMain);
  void* none = nullptr;
  // First wins: a second sim started while one is timed (--together's other copy) is not taken, as the one timed
  // may be inside a call right now (its depth would stay up and its counts be written from two threads).
  if (timed && g_simG.compare_exchange_strong(none, g, std::memory_order_acq_rel)) {
    g_owner.store(std::this_thread::get_id());  // (until the first beat's AdoptSimThread: the sim's loading)
    lua_gpg_prof_enter = Enter;
    lua_gpg_prof_exit = Exit;
    return true;
  }
  none = nullptr;
  g_skipG.compare_exchange_strong(none, g, std::memory_order_acq_rel);  // (left out of the interface's sum too, if free)
  return false;
}

void ForgetLuaState(lua_State* simMain) {
  if (!On() || !simMain) return;
  void* g = lua_gpg_global(simMain);
  void* v = g;
  g_simG.compare_exchange_strong(v, nullptr, std::memory_order_acq_rel);
  v = g;
  g_skipG.compare_exchange_strong(v, nullptr, std::memory_order_acq_rel);
}

bool IsTimedSim(lua_State* simMain) { return On() && simMain && IsSim(simMain); }

void AdoptSimThread(lua_State* simMain) {
  if (IsTimedSim(simMain)) g_owner.store(std::this_thread::get_id());
}

void NextSource(lua_State* L, int s) {
  if (Pick(L) == &g_sim) g_sim.next = s;
}

double TakeLuaMs() {
  if (!OnSimThread()) return 0;  // (another sim's phase timer: the timeline's scan)
  const double v = g_sim.sinceTake;
  g_sim.sinceTake = 0;
  return v;
}

double LuaMsTotal(int s) { return s >= 0 && s < kSources ? g_sim.bySource[s] : 0.0; }

double InterfaceLuaMs() { return static_cast<double>(g_uiNs.load(std::memory_order_relaxed)) / 1e6; }

void ResetLuaTotals() {
  if (!OnSimThread()) return;  // (another sim's first beat)
  g_sim.sinceTake = 0;
  for (double& v : g_sim.bySource) v = 0;
  g_uiNs = 0;
  // ... and the beat breakdown's counts: the start-up's sections, calls, samples and call times are not the
  // first beat's (they were listed in beat 1's hitch report: a "CreateUnit (all) x51", calls of 28 s)
  for (double& v : g_sim.beatBySource) v = 0;
  for (double& v : g_secMs) v = 0;
  for (int& v : g_secN) v = 0;
  g_sim.beatCalls.clear();
  g_samples.clear();
  g_sampleTotal = 0;
  g_fnTime.clear();
}

double PeakWorkingSetMB() {
#ifdef _WIN32
  PROCESS_MEMORY_COUNTERS pmc{};
  if (K32GetProcessMemoryInfo(GetCurrentProcess(), &pmc, sizeof pmc)) return static_cast<double>(pmc.PeakWorkingSetSize) / (1024.0 * 1024.0);
  return 0;
#else
  rusage ru{};
  if (getrusage(RUSAGE_SELF, &ru) == 0) return static_cast<double>(ru.ru_maxrss) / 1024.0;  // KiB on Linux
  return 0;
#endif
}

double CommittedMB() {
#ifdef _WIN32
  PROCESS_MEMORY_COUNTERS pmc{};
  if (K32GetProcessMemoryInfo(GetCurrentProcess(), &pmc, sizeof pmc)) return static_cast<double>(pmc.PagefileUsage) / (1024.0 * 1024.0);
#endif
  return 0;
}

// ---- the beat breakdown ----

double HitchMs() {
  static const double v = On() && std::getenv("MOHO64_PROFILE_HITCH") ? std::atof(std::getenv("MOHO64_PROFILE_HITCH")) : 0.0;
  return v;
}
bool Hitch() { return HitchMs() > 0; }
double NowMs() { return std::chrono::duration<double, std::milli>(Clock::now().time_since_epoch()).count(); }
int Depth() { return OnSimThread() ? g_sim.depth : 0; }
void NextLabel(lua_State* L, const std::string& label) {
  if (Pick(L) == &g_sim) g_sim.nextLabel = label;
}
void AddCall(std::string label, double ms) {
  if (ms >= 0.2 && OnSimThread()) g_sim.beatCalls.emplace_back(ms, "  (nested) " + std::move(label));
}
void AddSection(int s, double ms) {
  g_secMs[s] += ms;
  ++g_secN[s];
}

SectionTimer::SectionTimer(int s) {
  if (Hitch()) To(s);
}
void SectionTimer::To(int s) {
  if (!Hitch()) return;
  const double now = NowMs();
  if (s_ >= 0) AddSection(s_, now - t0_);
  s_ = s;
  t0_ = now;
}

void InstallLuaHooks(lua_State* L) {
  if (!IsSim(L)) return;  // (the sim's state and its threads only: the interface's scheduler makes threads too)
  if (TotFile()) {  // (MOHO64_PROFILE_LUATOTAL: instead of the beat's hooks)
    static const int n = std::getenv("MOHO64_PROFILE_LUATOTAL_N") ? std::atoi(std::getenv("MOHO64_PROFILE_LUATOTAL_N")) : 2000;
    if (TotCalls()) lua_sethook(L, TotHook, LUA_MASKCALL, 0);
    else lua_sethook(L, TotHook, LUA_MASKCOUNT, n);
    return;
  }
  if (!Hitch()) return;
  lua_gpg_prof_gc = GcHook;
  static const int sample = std::getenv("MOHO64_PROFILE_LUASAMPLE") ? std::atoi(std::getenv("MOHO64_PROFILE_LUASAMPLE")) : 0;
  static const bool calls = std::getenv("MOHO64_PROFILE_LUACALLS") != nullptr;
  if (sample > 0) lua_sethook(L, SampleHook, LUA_MASKCOUNT, sample);
  else if (calls) lua_sethook(L, CallHook, LUA_MASKCALL | LUA_MASKRET, 0);
}

std::string TakeBeatReport(uint32_t tick, double beatMs, bool* hitch) {
  *hitch = false;
  if (!OnSimThread()) return {};  // (another sim's beat: the counts are the timed sim's)
  *hitch = Hitch() && beatMs >= HitchMs();
  std::string r;
  if (*hitch) {
    static const char* const kSecNames[kSecs] = {
        "Lua collections", "CreateUnit (all)", "CreateUnit: heading", "CreateUnit: skeleton", "CreateUnit: id",
        "CreateUnit: collision shape", "CreateUnit: economy", "CreateUnit: motion blueprint",
        "CreateUnit: layer and height", "CreateUnit: entity grid", "CreateUnit: air, transport", "CreateUnit: intel",
        "CreateUnit: health, fuel, cap", "CreateUnit: script object and callbacks", "skeleton files read",
        "unit blueprint data read", "path grids made", "FlattenMapRect: heights", "FlattenMapRect: drawn ground",
        "FlattenMapRect: air terrain", "FlattenMapRect: path grids", "FlattenMapRect: units on it"};
    char b[256];
    std::snprintf(b, sizeof b, "profile hitch tick %u lua by source:", tick);
    r = b;
    for (int s = 0; s < kSources; ++s)
      if (g_sim.beatBySource[s] >= 0.05) {
        std::snprintf(b, sizeof b, " %s %.2f", SourceName(s), g_sim.beatBySource[s]);
        r += b;
      }
    std::snprintf(b, sizeof b, "\nprofile hitch tick %u engine sections:", tick);
    r += b;
    for (int s = 0; s < kSecs; ++s)
      if (g_secN[s] > 0) {
        std::snprintf(b, sizeof b, " %s x%d %.2f ms;", kSecNames[s], g_secN[s], g_secMs[s]);
        r += b;
      }
    auto& calls = g_sim.beatCalls;
    std::stable_sort(calls.begin(), calls.end(), [](const auto& a, const auto& c) { return a.first > c.first; });
    for (size_t i = 0; i < calls.size() && i < 16; ++i) {
      std::snprintf(b, sizeof b, "\nprofile hitch tick %u call %7.2f ms ", tick, calls[i].first);
      r += b;
      r += calls[i].second;
    }
    if (g_sampleTotal > 0) {
      std::vector<std::pair<int, std::string>> v;
      for (auto& [k, n] : g_samples) v.emplace_back(n, k);
      std::stable_sort(v.begin(), v.end(), [](const auto& a, const auto& c) { return a.first > c.first; });
      for (size_t i = 0; i < v.size() && i < 25; ++i) {
        std::snprintf(b, sizeof b, "\nprofile hitch tick %u lua sample %5.1f%% (%d of %d) ", tick,
                      100.0 * v[i].first / g_sampleTotal, v[i].first, g_sampleTotal);
        r += b;
        r += v[i].second;
      }
    }
    if (!g_fnTime.empty()) {
      std::vector<std::pair<double, std::string>> v;
      for (auto& [k, e] : g_fnTime) v.emplace_back(e.first, k + " (x" + std::to_string(e.second) + ")");
      std::stable_sort(v.begin(), v.end(), [](const auto& a, const auto& c) { return a.first > c.first; });
      for (size_t i = 0; i < v.size() && i < 40; ++i) {
        std::snprintf(b, sizeof b, "\nprofile hitch tick %u fn %8.2f ms ", tick, v[i].first);
        r += b;
        r += v[i].second;
      }
    }
  }
  for (double& v : g_sim.beatBySource) v = 0;
  for (double& v : g_secMs) v = 0;
  for (int& v : g_secN) v = 0;
  g_sim.beatCalls.clear();
  g_samples.clear();
  g_sampleTotal = 0;
  g_fnTime.clear();
  return r;
}

}  // namespace moho::prof
