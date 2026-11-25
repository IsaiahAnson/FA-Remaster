-- TvG Havoc Veterancy fix (FA Remastered). TvG's Blueprints.lua gives an UNTARGETABLE unit (the Othuy storm, energy
-- beings) no xpValue, so its OnCreate never sets self.xp or self.XpModfier; yet its AddXP (self.xp + amount) and
-- XPOverTime (self.XpModfier * ...) still run on such a unit. When that unit is the instigator, TvG's DoTakeDamage
-- calls instigator:AddXP before the stock DoTakeDamage, the arithmetic error aborts the call and the hit deals no damage.
-- So: AddXP and XPOverTime do nothing on a unit without those fields. The guard reads them at each call, so a unit
-- that gets them later levels as TvG has it. Argument lists as TvG's (its hook/lua/sim/Unit.lua: AddXP(self, amount),
-- XPOverTime(self)). In a do block so the local does not add to the hooked chunk's locals.
do
local TvGUnit = Unit
Unit = Class(TvGUnit) {
    AddXP = function(self, amount)
        if not self.xp then return end
        return TvGUnit.AddXP(self, amount)
    end,
    XPOverTime = function(self)
        if not self.XpModfier then return end
        return TvGUnit.XPOverTime(self)
    end,
}
end
