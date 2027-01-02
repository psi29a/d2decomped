// SPDX-License-Identifier: GPL-3.0-or-later
#include "driver.hpp"

#include "scenario.hpp"
#include "world_session.hpp"

#include <world.hpp>
#include <world/order.hpp>

#include <cstddef>
#include <format>
#include <optional>
#include <string>
#include <vector>

namespace d2d::runner {

std::vector<game::Order> to_orders(const game::World& world, int tick, const std::vector<PlayerOrder>& given) {
    std::vector<game::Order> orders;
    for (const auto& one : given) {
        // a scenario names a player by its index in the game; the World's orders carry the player's unit id
        if (one.player < 0 || std::size_t(one.player) >= world.players.size())
            throw ScenarioError("orders: tick " + std::to_string(tick) + ": no player " + std::to_string(one.player));
        orders.push_back({ world.players[std::size_t(one.player)]->id, one.command });
    }
    return orders;
}

RunResult drive(WorldSession& session, Driver& driver, int max_ticks, int checkpoint_every) {
    RunResult result;
    // `step` counts this call's budget; the session's own tick (cumulative, also for a session that already ran) labels
    // the callbacks and checkpoints.
    for (int step = 0; step < max_ticks; ++step) {
        const int tick = session.tick();
        std::vector<PlayerOrder> given;
        if (!driver.orders(tick, { tick, session.world(), session.data() }, given)) break;
        session.step(to_orders(session.world(), tick, given));
        const std::vector<std::string> lines = session.take_events();
        const bool last = step + 1 == max_ticks;
        std::optional<Checkpoint> checkpoint;
        if (last || (checkpoint_every > 0 && session.tick() % checkpoint_every == 0)) {
            checkpoint = Checkpoint{ session.tick(), session.state_hash(), session.world().fight.monsters.size() };
            result.checkpoints.push_back(*checkpoint);
        }
        driver.observe(tick, lines, checkpoint ? &*checkpoint : nullptr);
        result.events.insert(result.events.end(), lines.begin(), lines.end());
    }
    // a driver that stopped the run early still gets the end checkpoint, once, for the state it stopped in
    if (result.checkpoints.empty() || result.checkpoints.back().tick != session.tick())
        result.checkpoints.push_back({ session.tick(), session.state_hash(), session.world().fight.monsters.size() });
    result.ticks = session.tick();
    return result;
}

std::string format_checkpoint(const Checkpoint& checkpoint, bool sections) {
    auto line = std::format("H {} {:016x} {}", checkpoint.tick, checkpoint.hash.fnv, checkpoint.monsters);
    if (sections)
        for (const auto& section : checkpoint.hash.sections) line += std::format(" {}={:016x}", section.name, section.fnv);
    return line;
}

}  // namespace d2d::runner
