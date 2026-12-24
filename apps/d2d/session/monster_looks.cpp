// SPDX-License-Identifier: GPL-3.0-or-later
// What the client alone puts on a monster (session.hpp): a vulture's height, Duriel's burst, a catapult's ball.
#include "../render/world_view.hpp"
#include "../scene.hpp"
#include "../session.hpp"

#include <births.hpp>
#include <flight.hpp>
#include <level.hpp>
#include <uniques.hpp>

#include <algorithm>
#include <cstddef>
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

// FUN_004ad5f0 in his death: at frame 13 every overlay goes, and the splash behind and before him plays once and stays
// (FUN_00470390 kind 5).
bool duriel_splat(const Scene& scene, Unit& unit, const Monster& monster, std::uint32_t frame_ms, StateClock& clk) {
    constexpr std::uint32_t kBursts = 13;
    if (!std::ranges::contains(monster.mods, d2d::rules::umod::durieldead)) return false;
    if (monster.mode == "DT" && clk.now - monster.unit.mode_ms >= kBursts * frame_ms) clk.splats.try_emplace(monster.id, clk.now);
    const auto burst = clk.splats.find(monster.id);
    if (burst == clk.splats.end()) return false;
    unit.overs.clear();
    for (const std::size_t row : { std::size_t(0x9c), std::size_t(0x34) })   // durieldead_rear, durieldead_fwd: the last on is first
        if (row < scene.overlay_rows.size() && scene.overlay_rows[row]) unit.overs.push_back({ scene.overlay_rows[row], burst->second, true, true });
    return true;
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
