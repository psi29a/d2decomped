// SPDX-License-Identifier: GPL-3.0-or-later
// tools/emu/client_shows.py runs game.exe's own; skill-functions.md has the tables.
#include "player_shows.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "gamedata.hpp"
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

// cltdo 6 (FUN_004f25a0): a cltmissilea 15 pixels up.
// ponytail: the client counts its own blades, one in prgcalc1 + 1 frames, each for that row's Range (33 frames); these are the
// server's, one in prgcalc1 for its row's 40. Missing: a blade of the client's own, with the server's collision told to it.
void blade_look(const GameData& game_data, const d2d::rules::Skill& skill, Missile& blade) {
    const auto shown = game_data.missiles.find(skill.clt_missile_abc[0]);
    if (shown == game_data.missiles.end()) return;
    blade.look = &shown->second;
    blade.motion.position = { 0, 0, 15 };
}

}  // namespace d2d::game
