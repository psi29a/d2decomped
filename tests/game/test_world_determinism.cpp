// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Modding plan 1.5's bar (docs/design/modding.md): one scenario run twice
// (the same seed, the same commands, monsters, missiles and drops in it)
// gives the same event log and the same state hash at each tick. The
// second run is on the same GameData, after the first, with the heap
// shifted and its clock starting at another time, so state a World leaves
// behind in the tables or the process, an order that follows addresses and
// a rule that reads the clock's origin all show. Needs the game data.

#include <character.hpp>
#include <character_store.hpp>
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
#include <variant>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

constexpr int kTicks = 750;   // 30 s of game time

struct Hash {
    std::uint64_t value = 0xcbf29ce484222325ull;
    void add(std::uint64_t word) {
        for (int shift = 0; shift < 64; shift += 8) { value ^= (word >> shift) & 0xff; value *= 0x100000001b3ull; }
    }
    void add(const d2d::rules::Rng& rng) { add(rng.low); add(rng.high); }
};

struct Run {
    std::vector<std::uint64_t> hashes;   // a tick's
    std::vector<std::string> log;        // what the World said, a line an event, and the kills and drops it made
    int kills = 0, drops = 0, missiles = 0;
    std::size_t monsters = 0;   // the most at once
    int moves = 0, swings = 0;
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

Run play(const GameData& data, const Character& character, const Level& level, std::uint32_t start_ms = 60 * kTickMs) {
    Run run;
    World world(&data, -1, -1);
    world.enter(character);
    world.arrive(&level, float(level.ds1.width()) / 2, float(level.ds1.height()) / 2, "a test");
    std::uint32_t now_ms = start_ms;
    std::vector<int> dead;   // the monsters seen dead, by id
    for (int tick = 0; tick < kTicks; ++tick, now_ms += kTickMs) {
        // The monsters near the player go down to one hit, so the run has kills and drops in it.
        for (auto& monster : world.fight.monsters)
            if (monster.hit_points > 1 && monster.align == 0) monster.set_life_fine(256);
        const auto orders = orders_for(world, tick);
        run.monsters = std::max(run.monsters, world.fight.monsters.size());
        for (const auto& order : orders) (std::holds_alternative<cmd::Move>(order.command) ? run.moves : run.swings) += 1;
        const std::size_t ground_before = world.loot.ground.size();
        world.tick(orders, now_ms + kTickMs, now_ms);
        run.missiles += int(world.fight.missiles.size());
        for (const auto& monster : world.fight.monsters) {
            if (monster.hit_points > 0 || std::ranges::contains(dead, monster.id)) continue;
            dead.push_back(monster.id);
            run.log.push_back(std::format("{} death {} type {} at {} {}", tick, monster.id, monster.type, monster.unit.x.raw, monster.unit.y.raw));
            ++run.kills;
        }
        for (std::size_t at = ground_before; at < world.loot.ground.size(); ++at) {
            const auto& dropped = world.loot.ground[at];
            run.log.push_back(std::format("{} drop {} {} gold {}", tick, dropped.id, dropped.item.code, dropped.gold));
            ++run.drops;
        }
        for (const auto& player : world.players)
            for (const auto& event : std::exchange(player->events, {}))
                run.log.push_back(std::format("{} player {} event {}", tick, player->id, event.index()));
        run.hashes.push_back(state_hash(world, start_ms));
    }
    return run;
}

}  // namespace

int main() try {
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

    const Run first = play(*data, character, *moor);
    // Shift the heap: the second World's allocations land elsewhere.
    std::vector<std::unique_ptr<char[]>> ballast;
    for (int block = 1; block <= 64; ++block) ballast.push_back(std::make_unique<char[]>(std::size_t(block) * 97));
    // The second World's clock starts elsewhere, off the tick grid: the app's starts at the wall clock's first frame.
    const Run second = play(*data, character, *moor, 123457);

    std::printf("first run: %d kills, %d drops, %d missile-ticks, %zu log lines, %zu monsters, %d moves, %d swings\n", first.kills, first.drops, first.missiles, first.log.size(), first.monsters, first.moves, first.swings);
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
    std::printf("world determinism: ok, %zu ticks alike\n", first.hashes.size());
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_world_determinism: %s\n", error.what());
    return 1;
}
