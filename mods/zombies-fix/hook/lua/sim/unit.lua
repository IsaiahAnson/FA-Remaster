-- Zombies fix (FA Remastered), the unit side; README.md has the whole list. Zombies v7 (its hook/lua/sim/Unit.lua):
--  * Drops every hit on every unit, and leaves no wrecks, until its setup has found the zombie army (its
--    HandleDoTakeDamage and CreateWreckage return at once) - all game when setup fails.
--  * Its hook sets ScenarioInfo.ZombiesInitilized back to false when /lua/sim/unit.lua loads. In a game that has
--    no unit before the first tick, that is after setup ran, so the same: nothing takes damage all game.
--  * The zombie player's units are to be zombies from the start ("they only die once", its README), but a unit the
--    zombie player builds is still being built when it is created and is never looked at again: its first killing
--    blow heals it to full health instead.
--  * Timed decay kills the zombie player's commander too, and with it the zombie player.
--  * If its rising code errors, its fallback calls Log (no such function) and errors too: the hit would be lost.
-- So: a hit that is not a killing blow on a zombie-army unit that is not a zombie yet goes straight to the stock
-- damage code (as Zombies does, less its two brain lookups); that killing blow goes to Zombies' rising, and to the
-- stock damage code if the rising fails. Before Zombies is set up, or when it never is, damage and wrecks are
-- stock. The zombie player's units become zombies when they finish building; commanders do not decay.
-- The stock class Zombies wraps is the local oUnit of its hook, an upvalue of its methods: read with
-- debug.getupvalue (the sim has the debug library). In a do block so the locals do not add to the hooked chunk's.
do
-- Zombies' hook, just above in this chunk, cleared both flags. Put back what this fix's setup recorded, if it ran.
if ScenarioInfo.ZombiesFixSetup == 'ok' then
    ScenarioInfo.ZombiesInitilized = true
elseif ScenarioInfo.ZombiesFixSetup == 'failed' then
    ScenarioInfo.ZombiesFailedToInit = true
end

local ZUnit = Unit

local function UpvalueNamed(fn, wanted)
    if type(fn) ~= 'function' or not debug or not debug.getupvalue then return nil end
    local i = 1
    while true do
        local name, value = debug.getupvalue(fn, i)
        if name == nil then return nil end
        if name == wanted then return value end
        i = i + 1
    end
end

local StockUnit = UpvalueNamed(ZUnit.DoTakeDamage, 'oUnit')
local warnings = 0

if not StockUnit then
    WARN('Zombies fix: Zombies\' unit class (its oUnit) not found, so the fix is off')
else
    Unit = Class(ZUnit) {
        DoTakeDamage = function(self, instigator, amount, vector, damageType)
            local zombie = ScenarioInfo.Zombie
            if not ScenarioInfo.ZombiesInitilized or self.IsZombie or self:GetHealth() - amount > 0
                or self.Army ~= zombie.ArmyIndex then
                return StockUnit.DoTakeDamage(self, instigator, amount, vector, damageType)
            end
            -- The killing blow on a zombie-army unit that is not a zombie yet: Zombies makes it rise. Zombies asks
            -- the instigator for its brain, so it gets only a living unit.
            local zombiesInstigator = instigator
            if instigator and (IsDestroyed(instigator) or not IsUnit(instigator)) then zombiesInstigator = nil end
            local ok, msg = pcall(ZUnit.HandleDoTakeDamage, self, zombiesInstigator, amount, vector, damageType)
            if not ok then
                if warnings < 10 then
                    warnings = warnings + 1
                    WARN('Zombies fix: Zombies\' rising failed, so the unit takes the hit as usual: ' .. tostring(msg))
                end
                self.IsZombie = false
                return StockUnit.DoTakeDamage(self, instigator, amount, vector, damageType)
            end
        end,

        CreateWreckage = function(self, overkillRatio)
            if not ScenarioInfo.ZombiesInitilized then
                return StockUnit.CreateWreckage(self, overkillRatio)
            end
            return ZUnit.CreateWreckage(self, overkillRatio)
        end,

        OnStopBeingBuilt = function(self, builder, layer)
            local result = ZUnit.OnStopBeingBuilt(self, builder, layer)
            local zombie = ScenarioInfo.Zombie
            if ScenarioInfo.ZombiesInitilized and zombie.ZombifyByDefault and not self.IsZombie and not self.Dead
                and self.Army == zombie.ArmyIndex
                and not EntityCategoryContains(categories.INSIGNIFICANTUNIT, self)
                and not EntityCategoryContains(categories.UNTARGETABLE, self) then
                self:Zombify()
            end
            return result
        end,

        DecayUnitLoop = function(self)
            if EntityCategoryContains(categories.COMMAND, self) then return end
            return ZUnit.DecayUnitLoop(self)
        end,
    }
end
end
