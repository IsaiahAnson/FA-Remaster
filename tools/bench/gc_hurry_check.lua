-- gc_hurry_check.lua: moho64 --sim-lua (run in the sim state after the ticks): one collectgarbage() from a script,
-- with the Lua heap before and after (docs/profiling.md 8). MOHO64_GC_SCRIPTFULL=now: the cycle is finished at once,
-- the log has a "moho64 gc: cycle finished at once: cause script, ..., by <this file>:10" line and the heap drops;
-- =hurry (the default): nothing at once, no such line, the heap as it was (the cycle is hurried at the next beats).
local t = {}
for i = 1, 100000 do t[i] = {i} end
t = nil
local before = gcinfo()
-- (the call)
collectgarbage()
local after = gcinfo()
LOG('gc hurry check: heap ' .. before .. ' KB before, ' .. after .. ' KB after collectgarbage()')
