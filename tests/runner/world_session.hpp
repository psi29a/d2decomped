// SPDX-License-Identifier: GPL-3.0-or-later
// WorldSession: the headless runner's world tier. It builds GameData and the World itself from a Scenario, owns the
// tick (World::tick with fixed times, no clock) and holds the SEAL: setup operations are legal only before the first
// tick; afterwards apply_setup throws SealedError and counts the refusal. This is test-support code under tests/: the
// d2d target cannot link it, so setup operations exist only here and never in play. The seal is on apply_setup;
// world() stays mutable for tests, which can change the World without it.
#pragma once

#include "scenario.hpp"

#include <character_store.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <state_hash.hpp>
#include <world.hpp>
#include <world/order.hpp>

#include <cstdint>
#include <filesystem>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>

namespace d2d::runner {

struct SealedError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

struct SessionConfig {
    std::filesystem::path data_dir;        // holds d2data.mpq and the other MPQs
    std::filesystem::path patch_installer; // optional
};

class WorldSession {
public:
    // Throws std::runtime_error when the game data cannot be loaded; ScenarioError when the start level does not exist.
    WorldSession(const Scenario& scenario, const SessionConfig& config);
    // Test-only: the session over made-up data (tests/test_data.hpp) and the one level it starts on, so a rule of the
    // runner (the seal, the driver) runs without MPQs. The hero is a bare character: no items, no class tables.
    WorldSession(const Scenario& scenario, game::GameData data, std::unique_ptr<game::Level> start);
    WorldSession(const WorldSession&) = delete;
    WorldSession& operator=(const WorldSession&) = delete;

    // One setup operation. Refused (SealedError) once the first tick has run. A bad value throws ScenarioError.
    void apply_setup(const SetupOp& operation);
    // One tick with `orders`, at game time origin_ms + (tick + 1) * kTickMs. Seals the session (before the tick runs).
    void step(const std::vector<game::Order>& orders);

    [[nodiscard]] bool sealed() const { return sealed_; }
    [[nodiscard]] int tick() const { return tick_; }
    [[nodiscard]] int refused_setups() const { return refused_; }
    [[nodiscard]] game::World& world() { return *world_; }
    [[nodiscard]] const game::World& world() const { return *world_; }
    [[nodiscard]] const game::GameData& data() const { return *data_; }
    // game::hash_state of the World as it stands, times relative to origin_ms.
    [[nodiscard]] game::StateHash state_hash() const { return game::hash_state(*world_, *data_, t0_, tick_); }
    // The events the players were told since the last call (game::take_event_lines), tagged with the tick that just ran.
    [[nodiscard]] std::vector<std::string> take_events() { return game::take_event_lines(*world_, tick_ - 1); }

private:
    void start_world(const Scenario& scenario, const game::NewCharacter& made, const game::Level* start);
    std::uint32_t t0_;
    std::optional<game::GameData> data_;
    std::unique_ptr<game::World> world_;
    int tick_ = 0;
    bool sealed_ = false;
    int refused_ = 0;
};

}  // namespace d2d::runner
