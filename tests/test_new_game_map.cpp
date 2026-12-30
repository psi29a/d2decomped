// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2s
// The map and the act a new game gets, against game.exe's FUN_0056a090 and FUN_00568f20 (new_game_map_cases.inc: tools/emu/new_game_map.py --inc).
#include <d2s.hpp>
#include <new_game.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>

namespace {

// Game type (3 single player), a seed forced, difficulty, the game's own seed; the save's three bytes and map id; game.exe's seed and act.
struct Load { int type, forced, difficulty; std::uint32_t seed; std::array<std::uint8_t, 3> played; std::uint32_t map_id, answer; int act; };
constexpr Load kLoads[] = {
#define LOAD_CASES
#include "new_game_map_cases.inc"
#undef LOAD_CASES
};

// Difficulty, the player's act; the three bytes game.exe saves.
struct Save { int difficulty, act; std::array<std::uint8_t, 3> played; };
constexpr Save kSaves[] = {
#include "new_game_map_cases.inc"
};

d2d::d2s::Header save_of(const std::array<std::uint8_t, 3>& played, std::uint32_t map_id) {
    d2d::d2s::Header save;
    save.difficulty = played;
    save.map_id = map_id;
    return save;
}

}  // namespace

int main() try {
    using d2d::d2s::game_map_seed;
    int wrong = 0;
    for (const auto& row : kLoads) {
        d2d::d2s::NewGame game{ .difficulty = row.difficulty, .single_player = row.type == 3, .forced = {}, .fresh = row.seed };
        if (row.forced != 0) game.forced = row.seed;
        const auto seed = game_map_seed(save_of(row.played, row.map_id), game);
        if (seed == row.answer) continue;
        std::printf("type %d, forced %d, difficulty %d: %#x, theirs %#x\n", row.type, row.forced, row.difficulty, unsigned(seed), unsigned(row.answer));
        ++wrong;
    }

    // The act: the game's difficulty's byte alone is read, and it alone is written.
    using d2d::d2s::played_on;
    for (const auto& row : kLoads)
        if (const auto played = played_on(row.played, row.difficulty); (played[std::size_t(row.difficulty)] & 0x7f) != row.act) {
            std::printf("difficulty %d, byte %#x: act %d, theirs %d\n", row.difficulty, unsigned(row.played[std::size_t(row.difficulty)]), played[std::size_t(row.difficulty)] & 0x7f, row.act);
            ++wrong;
        }
    for (const auto& row : kSaves) {
        std::array<std::uint8_t, 3> before{ 0x01, 0x82, 0x03 };       // acts on the others, as d2d's older saves have them
        before[std::size_t(row.difficulty)] = std::uint8_t(row.act);
        if (played_on(before, row.difficulty) == row.played) continue;
        std::printf("difficulty %d, act %d: the other difficulties' bytes differ\n", row.difficulty, row.act);
        ++wrong;
    }

    // Last played on Normal: Normal keeps its map, Nightmare picked in the box gets a new one.
    const auto save = save_of({ 0x80, 0, 0 }, 0x111);
    assert(game_map_seed(save, { .difficulty = 0, .forced = {}, .fresh = 0x222 }) == 0x111);
    assert(game_map_seed(save, { .difficulty = 1, .forced = {}, .fresh = 0x222 }) == 0x222);
    assert(game_map_seed(save, { .difficulty = 0, .forced = 0x333, .fresh = 0x222 }) == 0x333);
    // A game hosted for others: a new map on every difficulty, --seed's when given.
    assert(game_map_seed(save, { .difficulty = 0, .single_player = false, .forced = {}, .fresh = 0x222 }) == 0x222);
    assert(game_map_seed(save, { .difficulty = 0, .single_player = false, .forced = 0x333, .fresh = 0x222 }) == 0x333);
    // d2d's own: a map id of 0 is no map (deviations.md improvement 2).
    assert(game_map_seed(save_of({ 0x80, 0, 0 }, 0), { .difficulty = 0, .forced = {}, .fresh = 0x222 }) == 0x222);

    // One run: a new map for each game that takes one, the next known ahead; a kept map uses none up.
    static std::uint32_t drawn = 0x80000010;
    d2d::d2s::MapSeeds seeds({}, [] { return drawn++; });
    const d2d::d2s::Header made = save_of({ 0x80, 0, 0 }, 0);
    assert(seeds.would_be(made, 0, true) == 0x10 && seeds.would_be(made, 0, true) == 0x10);
    const auto first = seeds.start(made, 0, true), kept = seeds.start(save, 0, true), second = seeds.start(save, 1, true), hosted = seeds.start(save, 0, false);
    // Hosting, the map laid out behind the menus is the one the game then has, whatever the save's.
    const auto ahead = seeds.would_be(save, 0, false), then = seeds.start(save, 0, false);
    assert(ahead == 0x13 && then == ahead);
    assert(first == 0x10 && kept == 0x111 && second == 0x11 && hosted == 0x12);
    d2d::d2s::MapSeeds fixed(0x90000333, [] { return drawn++; });   // --seed's as it's given
    const auto one = fixed.start(made, 0, true), two = fixed.start(save, 0, true), three = fixed.start(save, 1, false);
    assert(one == 0x90000333 && two == one && three == one);
    return wrong != 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_new_game_map: %s\n", error.what());
    return 1;
}
