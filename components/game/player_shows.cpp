// SPDX-License-Identifier: GPL-3.0-or-later
// tools/emu/client_shows.py runs game.exe's own; skill-functions.md has the tables.
#include "player_shows.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "gamedata.hpp"
#include "level.hpp"
#include "monster_shows.hpp"

#include <monsters.hpp>
#include <skills.hpp>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdlib>
#include <span>
#include <string>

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

// A pod for its row's frames, then its fade (FUN_004d2d70 at its end: AlwaysExplode), laid now to show then.
static void pod(const SightLayer& sights, const std::string& row, const ShownUnit& unit, int facing) {
    auto* made = sights.lay(row, unit.level, unit.x, unit.y);
    if (!made) return;
    made->dir = facing;
    const auto ends = made->dies;
    if (const auto* fade = made->info->explosion) {
        if (auto* fades = sights.lay(fade->name, unit.level, unit.x, unit.y)) {
            fades->dir = facing;
            fades->dies += ends - fades->born;
            fades->born = ends;
        }
    }
}

// cltdo 89 (FUN_004f0f30, States.txt vine_beast's cltactivefunc, on Skills.txt row 294), a client frame: once it's cltcalc2
// subtiles from where it last laid one, or as many frames on, a walking vine leaves cltmissilec or the row after, by its seed,
// a standing one cltmissiled, in place of the one it stands on. Its body has no picture of its own.
void vine_trail(const SightLayer& sights, const d2d::rules::Skill& skill, const ShownUnit& unit, const VineStep& step, Monster::VineTrail& trail, std::span<Missile> flying) {
    const auto& rows = sights.game_data.missiles;
    const auto stands = rows.find(skill.clt_missile_d), walks = rows.find(skill.clt_missile_abc[2]);
    if (stands == rows.end() || walks == rows.end()) return;
    const auto subtile = [](float cells) { return int(std::floor(cells * 5)); };
    const int at_x = subtile(unit.x), at_y = subtile(unit.y), act_x = sights.level.world_x * 5 + at_x, act_y = sights.level.world_y * 5 + at_y;
    const bool due = d2d::rules::ai_distance(act_x - trail.x, act_y - trail.y) >= step.apart || trail.count >= step.apart;
    ++trail.count;
    const bool walking = step.mode == "WL";
    if (!walking && step.mode != "NU") return;
    const auto second = walking && unit.seed(2) != 0
        ? std::ranges::find_if(rows, [&](const auto& entry) { return entry.second.id == walks->second.id + 1; }) : walks;
    if (!due || second == rows.end()) return;
    trail = { 0, act_x, act_y };
    if (walking) {
        pod(sights, second->first, unit, step.facing);
        return;
    }
    // The one under it (FUN_00641cb0: Size 2 covers a subtile each way) ends now.
    const auto under = std::ranges::find_if(flying, [&](const Missile& other) {
        return other.info == &stands->second && other.visual_only && sights.now_ms < other.dies && std::abs(subtile(other.x) - at_x) + std::abs(subtile(other.y) - at_y) <= 1;
    });
    if (under != flying.end()) {
        const auto fades = std::ranges::find_if(flying, [&](const Missile& other) {
            return other.info == under->info->explosion && other.born == under->dies && other.x == under->x && other.y == under->y;
        });
        if (fades != flying.end()) {
            fades->dies -= under->dies - sights.now_ms;
            fades->born = sights.now_ms;
        }
        under->dies = sights.now_ms;
    }
    pod(sights, stands->first, unit, step.facing);
}

// cltdo 6 (FUN_004f25a0), a client frame of the channel: with `count` (the skill entry's +0x18) under 1 a cltmissilea of the
// client's own, 15 pixels up, sent (off_x, off_y) subtiles to the target, and the count is `every` (prgcalc1); else it drops by one.
Missile* blade_throw(const SightLayer& sights, const d2d::rules::Skill& skill, const ShownUnit& unit, int off_x, int off_y, int every, int& count) {
    if (every <= 0) return nullptr;
    if (count >= 1) {
        --count;
        return nullptr;
    }
    count = every;
    auto* blade = sights.lay(skill.clt_missile_abc[0], unit.level, unit.x, unit.y);
    if (!blade) return nullptr;
    blade->motion.position = { 0, 0, 15 };
    SightLayer::send(*blade, off_x, off_y);
    return blade;
}

}  // namespace d2d::game
