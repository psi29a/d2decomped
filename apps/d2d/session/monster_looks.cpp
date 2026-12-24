// SPDX-License-Identifier: GPL-3.0-or-later
// What the client alone puts on a monster (session.hpp): a vulture's height, a catapult's ball.
#include "../render/world_view.hpp"
#include "../scene.hpp"
#include "../session.hpp"

#include <births.hpp>
#include <flight.hpp>
#include <level.hpp>

#include <algorithm>
#include <cstdint>
#include <iterator>

namespace d2d::client {

// FUN_004afce0.
void vulture_look(Unit& unit, const Monster& monster, StateClock& clk) {
    if (!monster.aloft && !clk.flights.contains(monster.id)) return;
    auto& flight = clk.flights[monster.id];
    flight.turn(monster.aloft, clk.now);
    unit.missile_motion = flight.motion;
    unit.motion_since = flight.since;
}

// FUN_004ae400 as it's born, fires (FUN_004af2e0) and, for catapult1, ends its attack (FUN_004af6a0); it goes with it
// (FUN_004d3070). `fires_ms`: how far into its attack it fires.
void catapult_load(const Scene& scene, const Level& level, Unit& unit, const Monster& monster, std::uint32_t fires_ms, StateClock& clk) {
    if (std::ranges::find(d2d::rules::kCatapults, monster.npc.hc_idx) == std::end(d2d::rules::kCatapults)) return;
    if (!monster.alive()) { clk.loads.erase(monster.id); return; }
    const auto [found, fresh] = clk.loads.try_emplace(monster.id);
    auto& load = found->second;
    if (fresh) load.seed = d2d::game::client_unit_seed(level, d2d::game::room_of(level, monster.unit.x, monster.unit.y));
    const bool attacks = monster.mode == "A1";
    const bool fires = attacks && load.fired != monster.unit.mode_ms && clk.now - monster.unit.mode_ms >= fires_ms;
    const bool ends = load.attacks && !attacks && monster.npc.hc_idx == d2d::rules::kCatapults[0];
    if (fires) load.fired = monster.unit.mode_ms;
    load.attacks = attacks;
    if (fresh || fires || ends) {
        const auto row = scene.missiles.find(d2d::rules::catapult_ball(load.seed));
        load.ball = row == scene.missiles.end() ? nullptr : &row->second;
        load.since = clk.now;
    }
    unit.ball = load.ball;
    unit.ball_since = load.since;
}

}  // namespace d2d::client
