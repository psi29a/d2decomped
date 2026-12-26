// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// test-sources: tests/runner/driver.cpp tests/runner/setup.cpp tests/runner/world_session.cpp
// test-includes: tests/runner
// The headless runner gives one result for one scenario (needs the game data, skips without): the same scenario run twice
// in one process, the second with the heap shifted and the clock's origin moved off the tick grid, gives the same state
// hash (every section) and the same event lines at EVERY tick. Controls: a command one tick later, another rng seed and
// another map seed each change it. The run is not trivial: monsters, a missile in flight and an item on the ground are
// there at some tick, and the hash moves.
#include <driver.hpp>
#include <install.hpp>
#include <policies.hpp>
#include <protocol.hpp>
#include <scenario.hpp>
#include <world_session.hpp>

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <set>
#include <string>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::runner;

namespace {

int failures = 0;
void check(bool passed, const char* what) {
    if (!passed) { std::fprintf(stderr, "FAIL: %s\n", what); ++failures; }
}

constexpr int kTicks = 300;

template <class F> bool throws_scenario(F&& call) {
    try { call(); } catch (const ScenarioError&) { return true; }
    return false;
}

// The scenario: zombies in the Blood Moor, a hero who goes to the Cold Plains, more monsters there (fallen shamans, who cast), an axe on the ground.
Scenario make_scenario(std::uint32_t seed, std::uint32_t rng_seed, std::uint32_t origin_ms) {
    Scenario scenario;
    scenario.seed = seed;
    scenario.hero_seed = 7;
    scenario.origin_ms = origin_ms;
    scenario.checkpoint_every = 1;
    scenario.setup = { setup::RngSeed{ rng_seed }, setup::Spawn{ "zombie1", 4 }, setup::Goto{ 3 }, setup::Spawn{ "fallenshaman1", 4 }, setup::Spawn{ "zombie1", 2 }, setup::Give{ "hax", 4, false } };
    return scenario;
}

// Records what the state shows before each tick, to prove the run has something in it.
class Watch final : public Driver {
public:
    explicit Watch(int shift) : shift_(shift) {}
    bool orders(int tick, const ReadView& view, std::vector<PlayerOrder>& out) override {
        most_monsters = std::max(most_monsters, view.world.fight.monsters.size());
        most_missiles = std::max(most_missiles, view.world.fight.missiles.size());
        most_ground = std::max(most_ground, view.world.loot.ground.size());
        return fight_nearest(tick - shift_, view, out);   // `shift_`: the control that moves every command one tick later
    }
    std::size_t most_monsters = 0, most_missiles = 0, most_ground = 0;

private:
    int shift_;
};

struct Outcome {
    RunResult result;
    std::size_t most_monsters = 0, most_missiles = 0, most_ground = 0;
};

Outcome run_one(const Scenario& scenario, const SessionConfig& config, int shift = 0) {
    WorldSession session(scenario, config);   // fresh game data every run
    for (const auto& operation : scenario.setup) session.apply_setup(operation);
    Watch watch(shift);
    Outcome outcome;
    outcome.result = drive(session, watch, kTicks, scenario.checkpoint_every);
    outcome.most_monsters = watch.most_monsters;
    outcome.most_missiles = watch.most_missiles;
    outcome.most_ground = watch.most_ground;
    return outcome;
}

// One line per checkpoint: tick, whole hash and every section.
std::vector<std::string> lines_of(const RunResult& result) {
    std::vector<std::string> lines;
    for (const auto& checkpoint : result.checkpoints) lines.push_back(format_checkpoint(checkpoint, true));
    return lines;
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
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!d2d::install::find_file(data_dir, "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const SessionConfig config{ data_dir, patch ? fs::path(patch) : fs::path{} };

    const Scenario base = make_scenario(4660, 99, 2400);
    const Outcome first = run_one(base, config);
    std::vector<std::unique_ptr<char[]>> ballast;
    for (int block = 1; block <= 64; ++block) ballast.push_back(std::make_unique<char[]>(std::size_t(block) * 97));
    const Outcome second = run_one(make_scenario(4660, 99, 123457), config);   // the clock's origin is no part of the state

    const auto first_lines = lines_of(first.result), second_lines = lines_of(second.result);
    check(first.result.ticks == kTicks && first_lines.size() == std::size_t(kTicks), "a checkpoint at every tick");
    // The first tick that differs is named, not just "differs".
    for (std::size_t tick = 0; tick < first_lines.size() && tick < second_lines.size(); ++tick)
        if (first_lines[tick] != second_lines[tick]) { std::fprintf(stderr, "FAIL: the two runs differ at tick %zu:\n  %s\n  %s\n", tick, first_lines[tick].c_str(), second_lines[tick].c_str()); ++failures; break; }
    check(first_lines == second_lines, "two runs of one scenario: the same state hash at every tick");
    check(first.result.events == second.result.events, "two runs of one scenario: the same event lines");
    for (const std::uint32_t origin : { 40u, 999u }) {   // below the 1000 ms day-clock reset as well
        const Outcome shifted = run_one(make_scenario(4660, 99, origin), config);
        check(lines_of(shifted.result) == first_lines && shifted.result.events == first.result.events, "a clock origin below the day-clock reset gives the same hashes and events");
    }

    // The sections after the header: the header word holds the tick, so a tick alone must not count as the state moving.
    std::set<std::vector<std::uint64_t>> distinct;
    for (const auto& checkpoint : first.result.checkpoints) {
        std::vector<std::uint64_t> state;
        for (const auto& section : checkpoint.hash.sections) if (section.name != "header") state.push_back(section.fnv);
        distinct.insert(state);
    }
    check(distinct.size() > std::size_t(kTicks) / 2, "the hash moves: more than half the ticks have a state of their own");
    check(first.most_monsters > 0, "monsters were there");
    check(first.most_missiles > 0, "a missile was in flight at some tick");
    check(first.most_ground > 0, "an item lay on the ground at some tick");
    check(!first.result.events.empty(), "the World said at least one event");
    std::printf("two runs: %zu ticks, %zu distinct states, %zu event lines, most monsters %zu, most missiles %zu, most ground items %zu\n",
                first_lines.size(), distinct.size(), first.result.events.size(), first.most_monsters, first.most_missiles, first.most_ground);

    // Controls: each change must show in the hash, or the equality above could be a hash that sees nothing.
    check(lines_of(run_one(base, config, 1).result) != first_lines, "control: every command one tick later differs");
    check(lines_of(run_one(make_scenario(4660, 98, 2400), config).result) != first_lines, "control: another rng seed differs");
    check(lines_of(run_one(make_scenario(4661, 99, 2400), config).result) != first_lines, "control: another map seed differs");

    // checkpoint_every: n gives every n-th tick and the last; 0 gives only the last. Each is the matching line of the every-tick run.
    for (const int every : { 7, 0 }) {
        Scenario scenario = base;
        scenario.checkpoint_every = every;
        const auto lines = lines_of(run_one(scenario, config).result);
        std::vector<std::string> expected;
        for (int tick = 1; tick <= kTicks; ++tick)
            if (tick == kTicks || (every > 0 && tick % every == 0)) expected.push_back(first_lines[std::size_t(tick - 1)]);
        check(lines == expected, every ? "checkpoint_every 7: every 7th tick and the last, equal to the every-tick lines" : "checkpoint_every 0: only the last tick");
    }

    // The driver stops the run (orders returns false), and a player that is not in the game is an error that names the tick.
    {
        WorldSession session(base, config);
        Stopper stop(10, 0);
        const RunResult stopped = drive(session, stop, kTicks, 1);
        check(stopped.ticks == 10 && stopped.checkpoints.size() == 10 && session.tick() == 10, "orders() false: the run stops before that tick");
        for (const int every : { 7, 0 }) {   // an early stop still ends on a checkpoint, once
            WorldSession early(base, config);
            Stopper stopper(10, 0);
            const RunResult cut = drive(early, stopper, kTicks, every);
            std::vector<int> ticks;
            for (const auto& checkpoint : cut.checkpoints) ticks.push_back(checkpoint.tick);
            check(ticks == (every ? std::vector<int>{ 7, 10 } : std::vector<int>{ 10 }), "an early stop keeps the end checkpoint (interval 7 and 0)");
        }
        {   // a session that already ran: callbacks and checkpoints carry the session's tick, not the loop count
            WorldSession advanced(base, config);
            advanced.step({});
            Stopper seen(10, 0);
            const RunResult more = drive(advanced, seen, 1, 1);
            check(more.ticks == 2 && more.checkpoints.size() == 1 && more.checkpoints[0].tick == 2, "drive on an advanced session labels the checkpoint with the session tick");
        }
        WorldSession other(base, config);
        Stopper wrong(10, 1);
        check(throws_scenario([&] { (void)drive(other, wrong, kTicks, 1); }) && other.tick() == 0, "an order for a player that is not in the game is refused before the tick");
        Stopper negative(10, -1);
        check(throws_scenario([&] { (void)drive(other, negative, kTicks, 1); }), "a negative player index is refused");
    }

    if (failures) return 1;
    std::printf("runner twice: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_runner_twice: %s\n", error.what());
    return 1;
}
