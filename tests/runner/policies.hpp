// SPDX-License-Identifier: GPL-3.0-or-later
// A policy the runner's tests share: walk at the nearest live monster, hit it when close. A choice made from the World's
// state alone, so two runs issue the same commands as long as the World stays the same.
#pragma once

#include "driver.hpp"

#include <ai/units.hpp>
#include <protocol.hpp>

#include <vector>

namespace d2d::runner {

inline bool fight_nearest(int tick, const ReadView& view, std::vector<PlayerOrder>& out) {
    if (tick % 5 != 0) return true;
    const auto& lead = view.world.lead();
    const float x = lead.player.x, y = lead.player.y;
    const game::Monster* nearest = nullptr;
    float best = 1e9f;
    for (const auto& monster : view.world.fight.monsters) {
        if (monster.hit_points <= 0) continue;
        const float dx = monster.unit.x - x, dy = monster.unit.y - y;
        if (const float distance = dx * dx + dy * dy; distance < best) { best = distance; nearest = &monster; }
    }
    if (!nearest) return true;
    const float to_x = nearest->unit.x, to_y = nearest->unit.y;
    if (best > 9.f) out.push_back({ 0, game::cmd::Move{ .x = to_x, .y = to_y, .fresh = true } });
    else out.push_back({ 0, game::cmd::UseSkill{ .skill = 0, .x = to_x, .y = to_y, .unit = nearest->id, .left = true } });
    return true;
}

}  // namespace d2d::runner
