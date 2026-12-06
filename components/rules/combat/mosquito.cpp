// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of mosquito.hpp's functions. Oracle: tools/emu/mosquito_bite.py
// (tests/test_mosquito_bite.cpp).
#include "mosquito.hpp"

#include "combat.hpp"
#include "points.hpp"
#include "rules.hpp"
#include "skills.hpp"

#include <algorithm>
#include <cstdint>

namespace d2d::rules {

// FUN_005cd910 (srvst 55): the seed is {target id + caster id, 666}
// (FUN_00650e30 / FUN_00650e40), the draw FUN_0045c3e0; the count goes in
// the skill node's +0x18 (FUN_00644560).
int mosquito_loops(const SkillTables& skill_tables, const Skill& skill, int lvl, std::uint32_t caster_id, std::uint32_t target_id) {
    const int least = eval_calc(skill_tables, skill.calc[0], {}, skill.id, lvl);
    const int most = eval_calc(skill_tables, skill.calc[1], {}, skill.id, lvl);
    Rng seed{ caster_id + target_id };
    return std::max(least + seed(most - least), 1);
}

// FUN_005cda00 (srvdo 107), 0x5cdaab..0x5cdb41: the physical (FUN_0056e170:
// MinDam..MaxDam at the level, << HitShift) and EMin..EMax (FUN_0056e0c0; the
// row's EType is empty, so physical too) into +8, each a draw below its span;
// then three draws of lo + a draw below hi - lo, lo and hi the physical's ends
// >> 8: the poison (+0x28, doubled) for ELen frames (+0x2c, FUN_00644f20), the
// mana (+0x3c) and the stamina (+0x40) drains, << 8.
MosquitoBite mosquito_bite(const SkillTables& skill_tables, const Skill& skill, int lvl, Rng& seed) {
    MosquitoBite bite;
    const int low = skill_phys(skill_tables, skill, {}, lvl, false), high = skill_phys(skill_tables, skill, {}, lvl, true);
    bite.physical = low + seed(high - low);
    const auto added = row_damage(skill.etype < 0 ? 0 : skill.etype, skill.emin, skill.emax, skill.emin_lev, skill.emax_lev, skill.hitshift, skill.elen, skill.elen_lev, lvl);
    bite.physical += added.elo + seed(added.ehi - added.elo);
    const int least = low >> 8, span = (high >> 8) - least;
    bite.poison = (least + seed(span)) * 2;
    bite.poison_length = elem_length(skill_tables, skill, {}, lvl);
    bite.mana = (least + seed(span)) << 8;
    bite.stamina = (least + seed(span)) << 8;
    return bite;
}

// 0x5cdb44..0x5cdb8a: MulDiv(+8, calc3, 100) (FUN_00483360) onto stat 6,
// at most the max life (FUN_00625d10); the caller caps it.
int mosquito_heal(const SkillTables& skill_tables, const Skill& skill, int lvl, const MosquitoBite& bite) {
    return mul_div(bite.physical, eval_calc(skill_tables, skill.calc[2], {}, skill.id, lvl), 100);
}

// FUN_0057c6c0 with reduce 1, no FUN_0057ec10: the physical reduced as a
// blast's (FUN_0057c1e0), the poison less its resistance and length
// reduction, the drains whole (no resist row; FUN_0057c420 heals by them).
Taken mosquito_taken(const Fighter& defender, const MosquitoBite& bite) {
    auto taken = blast_damage(defender, bite.physical, -1, 0);
    if (const int per = resisted(bite.poison, defender.res[3]); per > 0) {
        taken.poison = per;
        taken.poison_ticks = resisted(bite.poison_length, defender.plr);
    }
    taken.mana_drain_fine = bite.mana;
    taken.stamina_drain_fine = bite.stamina;
    return taken;
}

}  // namespace d2d::rules
