// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// test-sources: tests/runner/driver.cpp tests/runner/setup.cpp tests/runner/world_session.cpp
// test-includes: tests/runner
// The headless runner's own rules, on made-up data (tests/test_data.hpp), so CI runs them without the MPQs: the seal
// (the first tick closes setup, also when that tick throws; a refused call is counted and changes nothing), the
// driver (an early stop still ends on a checkpoint, an advanced session is labelled with its own tick, a player that
// is not in the game is refused before the tick), the scenario's own values (checked before any data is read), and a
// refused Give leaving the spawn rng where it was. The game-table numbers are test_runner_setup's and test_runner_twice's.
#include <driver.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <outdoor.hpp>
#include <protocol.hpp>
#include <scenario.hpp>
#include <test_data.hpp>
#include <world_session.hpp>

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::runner;
namespace game = d2d::game;

namespace {

int failures = 0;
void check(bool passed, const char* what) {
    if (!passed) { std::fprintf(stderr, "FAIL: %s\n", what); ++failures; }
}

template <class Error, class F> bool throws(F&& call) {
    try { call(); } catch (const Error&) { return true; }
    return false;
}

constexpr int kTiles = 20;

std::unique_ptr<game::Level> open_level() {
    auto level = std::make_unique<game::Level>();
    level->id = d2d::rules::level_ids::kBloodMoor;
    level->ds1 = d2d::ds1::Map(kTiles, kTiles, 1, 1);
    level->walk.assign(std::size_t(kTiles * 5 * kTiles * 5), std::uint16_t(0));
    level->rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kTiles, .height = kTiles });
    return level;
}

WorldSession make_session(const Scenario& scenario) {
    d2d::test::TestData fixtures;
    return WorldSession(scenario, std::move(fixtures.data), open_level());
}

// Stops after `stop` ticks (orders returns false), or names a player that is not in the game.
class Stopper final : public Driver {
public:
    Stopper(int stop, int player) : stop_(stop), player_(player) {}
    bool orders(int tick, const ReadView&, std::vector<PlayerOrder>& out) override {
        if (tick == stop_) return false;
        out.push_back({ player_, d2d::game::cmd::Move{ .x = 40.f, .y = 40.f, .fresh = true } });
        return true;
    }

private:
    int stop_, player_;
};

}  // namespace

int main() try {
    Scenario scenario;
    scenario.seed = 4660;
    scenario.start_level = d2d::rules::level_ids::kBloodMoor;
    const SessionConfig nowhere{ "/no/such/data/dir", {} };

    // The scenario's own values are checked before any game data is read: a ScenarioError, not "cannot load the game data".
    for (const int bad_class : { -1, 7, 100000 }) {
        Scenario bad = scenario; bad.hero_class = bad_class;
        check(throws<ScenarioError>([&] { WorldSession made(bad, nowhere); }), "a hero class outside 0..6 is refused");
        check(throws<ScenarioError>([&] { WorldSession made = make_session(bad); }), "a hero class outside 0..6 is refused (made-up data)");
    }
    for (const int bad_difficulty : { -1, 3 }) {
        Scenario bad = scenario; bad.difficulty = bad_difficulty;
        check(throws<ScenarioError>([&] { WorldSession made(bad, nowhere); }), "a difficulty outside 0..2 is refused");
    }
    {
        Scenario hell = scenario; hell.difficulty = 2;
        WorldSession made = make_session(hell);
        check(made.world().lead().character.header.active_difficulty() == 2, "difficulty 2: the hero's active difficulty is Hell");
    }

    // The seal: the first tick closes setup, for every operation, also when that first tick throws.
    {
        WorldSession failing = make_session(scenario);
        failing.world().turn_done = [] { throw std::runtime_error("turn_done"); };
        check(throws<std::runtime_error>([&] { failing.step({}); }), "a first step whose turn_done throws propagates");
        check(failing.sealed() && throws<SealedError>([&] { failing.apply_setup(setup::RngSeed{ 1 }); }), "a first step that threw still seals the session");
    }
    WorldSession session = make_session(scenario);
    check(!session.sealed() && session.tick() == 0, "a new session is open at tick 0");
    session.step({});
    check(session.sealed() && session.tick() == 1, "the first tick seals the session");
    const SetupOp all[] = { setup::RngSeed{ 1 }, setup::Goto{ 2 }, setup::Spawn{ "zombie1", 1 }, setup::Give{ "hax" }, setup::SetLevel{ 3 },
                            setup::SetStat{ 14, 1 }, setup::SetPoints{ 1, 1 }, setup::Quest{ 1, 1 } };
    const auto before = session.state_hash();
    const std::uint32_t rng_before = session.world().rng.low;
    int refused = 0;
    for (const auto& operation : all) refused += throws<SealedError>([&] { session.apply_setup(operation); });
    check(refused == 8 && session.refused_setups() == 8, "all eight operations are refused after the first tick and counted");
    const auto after = session.state_hash();
    check(after.fnv == before.fnv && session.world().rng.low == rng_before, "the refused calls changed nothing (state hash and rng unchanged)");
    check(after.sections.size() == before.sections.size() && std::equal(after.sections.begin(), after.sections.end(), before.sections.begin(), [](const auto& left, const auto& right) { return left.fnv == right.fnv; }), "the refused calls changed no hash section");

    // A Give that is refused (a code the game would show nothing for) draws nothing from the spawn rng.
    {
        WorldSession open = make_session(scenario);
        const std::uint32_t spawn_before = open.world().fight.spawning.game.low;
        check(throws<ScenarioError>([&] { open.apply_setup(setup::Give{ "zzzz", 2, true }); }), "an unknown item code is refused");
        check(open.world().fight.spawning.game.low == spawn_before, "a refused give leaves the spawn rng where it was");
        check(open.world().loot.ground.empty(), "a refused give leaves nothing on the ground");
    }

    // The rule checks setup makes itself, on made-up data: each is refused before anything changes.
    {
        d2d::test::TestData fixtures;
        fixtures.data.rules.item_info["hax"].flippy = "axe";   // a known code, so only the quality can refuse the give
        WorldSession open(scenario, std::move(fixtures.data), open_level());
        const auto fresh = open.state_hash();
        for (const int quality : { 0, 9, -1 })
            check(throws<ScenarioError>([&] { open.apply_setup(setup::Give{ "hax", quality }); }), "give: a quality outside 1..8 is refused");
        check(throws<ScenarioError>([&] { open.apply_setup(setup::SetPoints{ -2, 0 }); }), "set_points: a stat value below -1 is refused");
        check(throws<ScenarioError>([&] { open.apply_setup(setup::SetPoints{ 0, -2 }); }), "set_points: a skill value below -1 is refused");
        for (const int flags : { -1, 0x10000 })
            check(throws<ScenarioError>([&] { open.apply_setup(setup::Quest{ 1, flags }); }), "quest: flags that do not fit 16 bits are refused");
        for (const int quest : { -1, 1000 })
            check(throws<ScenarioError>([&] { open.apply_setup(setup::Quest{ quest, 1 }); }), "quest: a quest word outside the table is refused");
        check(open.state_hash().fnv == fresh.fnv && !open.sealed(), "the refused setup calls changed nothing and left the session open");
    }

    // A gold pile keeps the "<amount> Gold" label Loot::put built (no identified state to rebuild it from).
    {
        d2d::test::TestData fixtures;
        fixtures.data.rules.item_info["gld"].flippy = "gold";
        fixtures.data.rules.item_info["hax"].flippy = "axe";
        WorldSession open(scenario, std::move(fixtures.data), open_level());
        open.apply_setup(setup::Give{ "gld" });
        const auto& pile = open.world().loot.ground.back();
        check(pile.item.code == "gld" && pile.gold > 0 && pile.label == std::to_string(pile.gold) + " Gold", "a given gold pile keeps its \"<amount> Gold\" label");
    }

    // The live character is the scenario's: class, name and hardcore bit (World::take_character copies the header).
    {
        Scenario hardcore = scenario;
        hardcore.hero_class = 2; hardcore.hero_name = "Pally"; hardcore.hardcore = true;
        WorldSession made = make_session(hardcore);
        const auto& header = made.world().lead().character.header;
        check(header.cls == 2 && header.name == "Pally" && header.hardcore(), "the live header carries the scenario's class, name and hardcore bit");
        check(!make_session(scenario).world().lead().character.header.hardcore(), "a softcore scenario is not hardcore");
    }

    // The driver stops the run (orders returns false), and a player that is not in the game is an error that names the tick.
    {
        WorldSession stopping = make_session(scenario);
        Stopper stop(10, 0);
        const RunResult stopped = drive(stopping, stop, 40, 1);
        check(stopped.ticks == 10 && stopped.checkpoints.size() == 10 && stopping.tick() == 10, "orders() false: the run stops before that tick");
        for (const int every : { 7, 0 }) {   // an early stop still ends on a checkpoint, once
            WorldSession early = make_session(scenario);
            Stopper stopper(10, 0);
            const RunResult cut = drive(early, stopper, 40, every);
            std::vector<int> ticks;
            for (const auto& checkpoint : cut.checkpoints) ticks.push_back(checkpoint.tick);
            check(ticks == (every ? std::vector<int>{ 7, 10 } : std::vector<int>{ 10 }), "an early stop keeps the end checkpoint (interval 7 and 0)");
        }
        {   // a session that already ran: callbacks and checkpoints carry the session's tick, not the loop count
            WorldSession advanced = make_session(scenario);
            advanced.step({});
            Stopper seen(10, 0);
            const RunResult more = drive(advanced, seen, 1, 1);
            check(more.ticks == 2 && more.checkpoints.size() == 1 && more.checkpoints[0].tick == 2, "drive on an advanced session labels the checkpoint with the session tick");
        }
        WorldSession other = make_session(scenario);
        Stopper wrong(10, 1);
        check(throws<ScenarioError>([&] { (void)drive(other, wrong, 40, 1); }) && other.tick() == 0, "an order for a player that is not in the game is refused before the tick");
        Stopper negative(10, -1);
        check(throws<ScenarioError>([&] { (void)drive(other, negative, 40, 1); }), "a negative player index is refused");
    }

    if (failures) return 1;
    std::printf("runner rules (made-up data): ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_runner_rules: %s\n", error.what());
    return 1;
}
