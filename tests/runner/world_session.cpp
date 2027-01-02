// SPDX-License-Identifier: GPL-3.0-or-later
#include "world_session.hpp"

#include "scenario.hpp"
#include "setup.hpp"

#include <character.hpp>
#include <character_store.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <world.hpp>
#include <world/order.hpp>

#include <cstddef>
#include <cstdint>
#include <iterator>
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>
#include <variant>
#include <vector>

namespace d2d::runner {

const char* setup_name(const SetupOp& operation) {
    static constexpr const char* kNames[] = { "rng_seed", "goto", "spawn", "give", "set_level", "set_stat", "set_points", "quest" };
    static_assert(std::size(kNames) == std::variant_size_v<SetupOp>, "a setup operation without a name");
    return kNames[operation.index()];
}

// The scenario's own values, checked before any game data is read (so the check needs no MPQs).
static const Scenario& checked(const Scenario& scenario) {
    if (scenario.hero_class < 0 || scenario.hero_class > 6) throw ScenarioError("hero_class: " + std::to_string(scenario.hero_class) + " is not 0 to 6");
    if (scenario.difficulty < 0 || scenario.difficulty > 2) throw ScenarioError("difficulty: " + std::to_string(scenario.difficulty) + " is not 0, 1 or 2");
    return scenario;
}

WorldSession::WorldSession(const Scenario& scenario, const SessionConfig& config)
    : t0_(checked(scenario).origin_ms), data_(game::load_game_data(config.data_dir, config.patch_installer, scenario.seed)) {
    if (!data_) throw std::runtime_error("cannot load the game data from " + config.data_dir.string());
    game::wait_for_level_builds = true;   // levels are installed in id order, never "when a thread is done" (state_hash.hpp); a process-wide flag, never reset
    const game::Level* start = data_->level(scenario.start_level);
    if (!start) throw ScenarioError("start.level: no such level " + std::to_string(scenario.start_level));
    d2d::rules::Rng rng{ scenario.hero_seed };
    auto made = game::new_character(*data_, scenario.hero_class, scenario.hero_name, scenario.hardcore, scenario.expansion, rng);
    start_world(scenario, made, start);
}

WorldSession::WorldSession(const Scenario& scenario, game::GameData data, std::unique_ptr<game::Level> start)
    : t0_(checked(scenario).origin_ms), data_(std::move(data)) {
    const game::Level* level = start.get();
    if (!level) throw ScenarioError("start.level: no level given");
    data_->levels[level->id] = std::move(start);
    game::NewCharacter bare;
    bare.header.status = std::uint8_t((scenario.expansion ? 0x20 : 0) | (scenario.hardcore ? 0x04 : 0));   // as new_character sets them
    bare.header.cls = std::uint8_t(scenario.hero_class);
    bare.header.name = scenario.hero_name;
    start_world(scenario, bare, level);
}

void WorldSession::start_world(const Scenario& scenario, const game::NewCharacter& made, const game::Level* start) {
    game::Character character;
    character.character_class = scenario.hero_class;
    character.name = scenario.hero_name;
    character.header = made.header;
    for (auto& byte : character.header.difficulty) byte = 0;
    character.header.difficulty[std::size_t(scenario.difficulty)] = 0x80;   // the active difficulty (act 1)
    character.stats = made.stats;
    character.items = made.items;
    character.panel = game::panel_stats(*data_, character.header, character.items, character.stats);
    character.expansion = scenario.expansion;
    world_ = std::make_unique<game::World>(&*data_, -1, -1);
    world_->now = t0_;   // before enter(): it starts the day clock from it
    world_->enter(character);
    world_->arrive(start, float(start->ds1.width()) / 2, float(start->ds1.height()) / 2, "runner start");
}

void WorldSession::apply_setup(const SetupOp& operation) {
    if (sealed()) {
        ++refused_;
        throw SealedError(std::string("setup operation \"") + setup_name(operation) + "\" refused: the session is sealed (the first tick has run)");
    }
    detail::apply_setup_op(*world_, *data_, operation);
}

void WorldSession::step(const std::vector<game::Order>& orders) {
    const std::uint32_t now = t0_ + std::uint32_t(tick_ + 1) * game::kTickMs;
    sealed_ = true;   // before the tick: a first step that throws must not reopen setup
    world_->tick(orders, now, now - game::kTickMs);
    ++tick_;
}

}  // namespace d2d::runner
