// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// test-includes: apps/d2d
// The headless stepping clock (apps/d2d/frame_clock.hpp, `--frame-clock stepping`) drives the frame
// loop the session runs (ClientSession::update advances rules::GameClock, session/walk.cpp:518-547 runs the World's
// fixed ticks): each frame is exactly one 40 ms World tick, and the run, monsters, missiles and drops
// in it, is the same twice in one process (the second after a shifted heap). With `--hashes` the
// test prints "<tick> <state hash>" lines, so a script can compare separate processes.
// Needs the game data.

#include "frame_clock.hpp"

#include <character.hpp>
#include <character_store.hpp>
#include <game_clock.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <world.hpp>
#include <world/events.hpp>
#include <world/order.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <format>
#include <memory>
#include <string>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

// The two clocks that must agree: the frame clock's step and the game clock's tick.
static_assert(d2d::client::kFrameTickMs == d2d::rules::GameClock::kTickMs);

namespace {

constexpr int kFrames = 750;   // 30 s of game time

struct Hash {
    std::uint64_t value = 0xcbf29ce484222325ull;
    void add(std::uint64_t word) {
        for (int shift = 0; shift < 64; shift += 8) { value ^= (word >> shift) & 0xff; value *= 0x100000001b3ull; }
    }
    void add(const d2d::rules::Rng& rng) { add(rng.low); add(rng.high); }
};

std::uint64_t state_hash(const World& world, std::uint32_t start_ms) {
    Hash hash;
    hash.add(world.rng);
    for (const auto& player : world.players) {
        hash.add(std::uint64_t(player->id));
        hash.add(player->seed);
        hash.add(player->player.x.raw);
        hash.add(player->player.y.raw);
        hash.add(std::uint64_t(player->character.items.size()));
    }
    for (const auto& monster : world.fight.monsters) {
        hash.add(std::uint64_t(monster.id));
        hash.add(std::uint64_t(monster.type));
        hash.add(monster.seed);
        hash.add(monster.unit.x.raw);
        hash.add(monster.unit.y.raw);
        for (const char letter : monster.mode) hash.add(std::uint64_t(std::uint8_t(letter)));
        hash.add(std::uint64_t(std::int64_t(monster.life_fine())));
    }
    for (const auto& missile : world.fight.missiles) {
        hash.add(std::uint64_t(missile.info ? missile.info->id : -1));
        hash.add(std::uint64_t(std::llround(double(missile.x) * 1024)));
        hash.add(std::uint64_t(std::llround(double(missile.y) * 1024)));
        hash.add(missile.born - start_ms);   // times from the run's start: the clock's origin is no part of the state
        hash.add(missile.dies - start_ms);
    }
    for (const auto& ground : world.loot.ground) {
        hash.add(std::uint64_t(ground.id));
        hash.add(std::uint64_t(ground.gold));
        hash.add(std::uint64_t(std::llround(double(ground.x) * 1024)));
        hash.add(std::uint64_t(std::llround(double(ground.y) * 1024)));
        for (const char letter : ground.item.code) hash.add(std::uint64_t(std::uint8_t(letter)));
        hash.add(std::uint64_t(std::int64_t(ground.item.quantity)));
        for (const auto& prop : ground.item.props) {
            hash.add(std::uint64_t(std::int64_t(prop.stat)));
            hash.add(std::uint64_t(std::int64_t(prop.param)));
            hash.add(std::uint64_t(std::int64_t(prop.value)));
        }
    }
    return hash.value;
}

// The player walks at the nearest live monster and hits it when close:
// a choice made from the World's state alone, so two runs issue the same
// commands as long as the World stays the same.
std::vector<Order> orders_for(const World& world, int tick) {
    std::vector<Order> orders;
    if (tick % 5 != 0) return orders;
    const auto& lead = world.lead();
    const float x = lead.player.x, y = lead.player.y;
    const Monster* nearest = nullptr;
    float best = 1e9f;
    for (const auto& monster : world.fight.monsters) {
        if (monster.hit_points <= 0) continue;
        const float dx = monster.unit.x - x, dy = monster.unit.y - y;
        if (const float distance = dx * dx + dy * dy; distance < best) { best = distance; nearest = &monster; }
    }
    if (!nearest) return orders;
    const float to_x = nearest->unit.x, to_y = nearest->unit.y;
    if (best > 9.f) orders.push_back({ lead.id, cmd::Move{ .x = to_x, .y = to_y, .fresh = true } });
    else orders.push_back({ lead.id, cmd::UseSkill{ .skill = 0, .x = to_x, .y = to_y, .unit = nearest->id, .left = true } });
    return orders;
}

struct Run {
    std::vector<std::uint64_t> hashes;   // a frame's
    std::vector<std::string> log;
    int kills = 0, drops = 0, missiles = 0;
    int ticks = 0;
};

// One frame, as ClientSession::update and ::walk run it (a mirror, not the session): the frame's time
// through the game clock, then the World's ticks while a tick's worth has passed (at most five). Like
// the real loop, the first frame runs no tick (the World starts a tick behind the clock's first time).
Run play(const GameData& data, const Character& character, const Level& level, d2d::client::FrameClock& frame_clock) {
    Run run;
    World world(&data, -1, -1);
    world.enter(character);
    world.arrive(&level, float(level.ds1.width()) / 2, float(level.ds1.height()) / 2, "a test");
    d2d::rules::GameClock clock;
    std::uint32_t world_ms = 0;
    std::vector<int> dead;
    for (int frame = 0; frame < kFrames; ++frame) {
        std::uint32_t last_ms = clock.game_ms;   // as update.cpp keeps it
        std::uint32_t frame_ms = clock.advance(frame_clock.now_ms(), false);
        if (last_ms == 0) last_ms = frame_ms;
        if (world_ms == 0) world_ms = frame_ms - std::min<std::uint32_t>(frame_ms - last_ms, kTickMs);   // walk.cpp:518
        int ticks_this_frame = 0;
        for (; frame_ms - world_ms >= kTickMs && ticks_this_frame < 5; ++ticks_this_frame) {
            const int tick = run.ticks;
            for (auto& monster : world.fight.monsters)   // near the player they go down to one hit: kills and drops
                if (monster.hit_points > 1 && monster.align == 0) monster.set_life_fine(256);
            const auto orders = orders_for(world, tick);
            const std::size_t ground_before = world.loot.ground.size();
            world.tick(orders, world_ms + kTickMs, world_ms);
            world_ms += kTickMs;
            ++run.ticks;
            run.missiles += int(world.fight.missiles.size());
            for (const auto& monster : world.fight.monsters) {
                if (monster.hit_points > 0 || std::ranges::contains(dead, monster.id)) continue;
                dead.push_back(monster.id);
                run.log.push_back(std::format("{} death {} type {} at {} {}", tick, monster.id, monster.type, monster.unit.x.raw, monster.unit.y.raw));
                ++run.kills;
            }
            for (std::size_t at = ground_before; at < world.loot.ground.size(); ++at) {
                const auto& dropped = world.loot.ground[at];
                std::string props;
                for (const auto& prop : dropped.item.props) props += std::format(" {}/{}/{}", prop.stat, prop.param, prop.value);
                run.log.push_back(std::format("{} drop {} {} qty {} props{} gold {}", tick, dropped.id, dropped.item.code, dropped.item.quantity, props, dropped.gold));
                ++run.drops;
            }
            for (const auto& player : world.players)
                for (const auto& event : std::exchange(player->events, {}))
                    run.log.push_back(std::format("{} player {} event {}", tick, player->id, event.index()));
        }
        // Stepping: a frame is a tick (the first frame none), none missed and none run twice.
        if (ticks_this_frame != (frame == 0 ? 0 : 1)) { std::fprintf(stderr, "frame %d ran %d World ticks, not %d\n", frame, ticks_this_frame, frame == 0 ? 0 : 1); std::exit(1); }
        run.hashes.push_back(state_hash(world, 0));
    }
    return run;
}

}  // namespace

int main(int argc, char** argv) try {
    const bool print_hashes = argc > 1 && std::string(argv[1]) == "--hashes";
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
    assert(moor);

    d2d::rules::Rng rng(7);
    constexpr int kBarbarian = 4;
    auto made = new_character(*data, kBarbarian, "Twice", false, true, rng);
    Character character;
    character.character_class = kBarbarian;
    character.name = "Twice";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);

    d2d::client::SteppingClock clock_a;
    const Run first = play(*data, character, *moor, clock_a);
    // Shift the heap: the second World's allocations land elsewhere.
    std::vector<std::unique_ptr<char[]>> ballast;
    for (int block = 1; block <= 64; ++block) ballast.push_back(std::make_unique<char[]>(std::size_t(block) * 97));
    d2d::client::SteppingClock clock_b;
    const Run second = play(*data, character, *moor, clock_b);

    std::printf("first run: %d ticks, %d kills, %d drops, %d missile-ticks, %zu log lines\n", first.ticks, first.kills, first.drops, first.missiles, first.log.size());
    assert(first.ticks == kFrames - 1);   // none on the first frame
    assert(first.kills > 0 && first.drops > 0 && first.missiles > 0);
    for (std::size_t tick = 0; tick < first.hashes.size(); ++tick) {
        if (first.hashes[tick] == second.hashes[tick]) continue;
        std::fprintf(stderr, "the state differs at tick %zu\n", tick);
        return 1;
    }
    for (std::size_t line = 0; line < first.log.size() || line < second.log.size(); ++line) {
        const std::string mine = line < first.log.size() ? first.log[line] : "(none)";
        const std::string theirs = line < second.log.size() ? second.log[line] : "(none)";
        if (mine == theirs) continue;
        std::fprintf(stderr, "the logs differ at line %zu: %s / %s\n", line, mine.c_str(), theirs.c_str());
        return 1;
    }
    if (print_hashes)
        for (std::size_t tick = 0; tick < first.hashes.size(); ++tick) std::printf("%zu %016llx\n", tick, static_cast<unsigned long long>(first.hashes[tick]));
    std::printf("stepping clock: ok, %zu frames alike\n", first.hashes.size());
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_frame_clock_world: %s\n", error.what());
    return 1;
}
