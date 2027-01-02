// SPDX-License-Identifier: GPL-3.0-or-later
// The Driver: what an outside program is to the runner. The runner calls it in this order every tick: orders(tick, view),
// then the runner ticks, then observe(tick, events, checkpoint). A driver may take as long as it likes inside a call: the
// simulation reads no clock, so waiting cannot change the result. No socket, thread, clock or SDL here
// (tests/game/test_runner_includes.cpp checks this directory). A test writes its own Driver (policies.hpp has a shared
// one as a function).
#pragma once

#include "world_session.hpp"

#include <protocol.hpp>
#include <state_hash.hpp>
#include <world.hpp>
#include <world/order.hpp>

#include <cstddef>
#include <string>
#include <vector>

namespace d2d::runner {

// Read access for a driver: the state as it stands before the tick runs. Const on purpose: orders are the only way in.
struct ReadView {
    int tick = 0;                      // the tick about to run (0-based)
    const game::World& world;
    const game::GameData& data;
};

struct PlayerOrder {
    int player = 0;                    // index in the game (0 = the lead)
    game::Command command;
};

struct Checkpoint {
    int tick = 0;                      // ticks run so far
    game::StateHash hash;              // game::hash_state
    std::size_t monsters = 0;
};

struct RunResult {
    int ticks = 0;
    std::vector<Checkpoint> checkpoints;   // every `checkpoint_every` ticks and at the end
    std::vector<std::string> events;       // game::take_event_lines of every tick, in tick order
};

class Driver {
public:
    virtual ~Driver() = default;
    // Appends the commands given before tick `tick` runs. False: stop here (no further tick).
    virtual bool orders(int tick, const ReadView& view, std::vector<PlayerOrder>& out) = 0;
    // After the tick: its event lines, and the checkpoint when this tick has one.
    virtual void observe(int tick, const std::vector<std::string>& events, const Checkpoint* checkpoint) {
        (void)tick; (void)events; (void)checkpoint;
    }
};

// The World's orders for the player-indexed ones (throws ScenarioError for a player that is not in the game).
[[nodiscard]] std::vector<game::Order> to_orders(const game::World& world, int tick, const std::vector<PlayerOrder>& given);

// The tick loop over any driver. The caller applied the setup operations already.
[[nodiscard]] RunResult drive(WorldSession& session, Driver& driver, int max_ticks, int checkpoint_every);

// The checkpoint line: `H <tick> <fnv hex> <monsters>`; with `sections`, ` <section>=<fnv hex>` for every hash section.
[[nodiscard]] std::string format_checkpoint(const Checkpoint& checkpoint, bool sections = false);

}  // namespace d2d::runner
