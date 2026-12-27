// SPDX-License-Identifier: GPL-3.0-or-later
// tools/emu/client_shows.py runs game.exe's own; skill-functions.md has the tables.
#include "player_shows.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "monster_shows.hpp"

#include <skills.hpp>

#include <cstddef>

namespace d2d::game {

// cltdo 87 (FUN_004e3eb0, States.txt shiverarmor's cltactivefunc): one of cltmissilea thrown from the unit every cltcalc1
// frames, to cltcalc2 subtiles off at most, up to a height below cltcalc3, 30 for none.
void shiver_sparkle(const SightLayer& sights, const d2d::rules::Skill& skill, const ShownUnit& unit, const Sparkles& how, int count) {
    if (how.every <= 0 || how.spread <= 0 || how.rise <= 0 || count % how.every != 0) return;
    const int off_x = unit.seed(2 * how.spread + 1) - how.spread, off_y = unit.seed(2 * how.spread + 1) - how.spread, height = unit.seed(how.rise);
    auto* made = sights.lay(skill.clt_missile_abc[0], unit.level, unit.x, unit.y);
    if (!made) return;
    SightLayer::send(*made, off_x, off_y);
    lob(sights.level, *made, height > 0 ? height : kLobHeight);
}

// FUN_004e3ab0, a unit under state blaze on a new subtile: cltmissileb, c or a by its seed.
Missile* blaze_fire(const SightLayer& sights, const d2d::rules::Skill& skill, const ShownUnit& unit) {
    const auto pick = std::size_t(unit.seed(3));
    return sights.lay(skill.clt_missile_abc[(pick + 1) % 3], unit.level, unit.x, unit.y);
}

}  // namespace d2d::game
