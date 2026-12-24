// SPDX-License-Identifier: GPL-3.0-or-later
// What a client puts on a monster as it's born (FUN_004656c0, by its MonStats row; tools/emu/monster_births.py).
#pragma once

#include <rules.hpp>

#include <algorithm>
#include <array>
#include <cstdint>
#include <iterator>

namespace d2d::rules {

struct MonsterBirth {
    int row = -1;
    int overlay = -1;            // Overlay.txt's row, -1 none
    bool loops = false;          // for good, else once
    int then = -1;               // the looping row it turns into
    std::array<std::int32_t, 3> place{};   // its motion record's, pixels
    std::int32_t rise = 0, rise_to = 0;    // ... its z velocity and that velocity's limit
    bool until_over = false;               // ... stopped at or over the limit, else at or under it
};

inline constexpr MonsterBirth kMonsterBirths[] = {
    { .row = 242, .overlay = 122, .loops = true },                                      // Mephisto
    { .row = 333, .overlay = 186 },                                                     // the Diablo clone
    { .row = 340, .place = { -32, -32, 0 } }, { .row = 341, .place = { -32, 32, 0 } },  // boneprison1..4
    { .row = 342, .place = { 32, 32, 0 } }, { .row = 343, .place = { 32, -32, 0 } },
    { .row = 351, .overlay = 172, .then = 175 }, { .row = 352, .overlay = 173, .then = 176 }, { .row = 353, .overlay = 174, .then = 177 },   // Hydra's heads
    { .row = 406, .place = { 0, 0, -55 }, .rise = 1, .rise_to = 50, .until_over = true },                   // Izual's ghost
    { .row = 417, .overlay = 270 }, { .row = 418, .overlay = 270 },                     // the Shadows
    { .row = 543, .overlay = 275, .loops = true },                                      // Baal on his throne
    { .row = 704, .overlay = 122, .loops = true },                                      // Uber Mephisto
};

[[nodiscard]] inline const MonsterBirth* monster_birth(int row) {
    const auto* found = std::ranges::find(kMonsterBirths, row, &MonsterBirth::row);
    return found != std::end(kMonsterBirths) ? found : nullptr;
}

// The ball a catapult is loaded with (FUN_004ae400): as it's born, as it fires, and for catapult1 as its attack ends.
inline constexpr int kCatapults[] = { 497, 498, 499, 500 };
[[nodiscard]] inline const char* catapult_ball(Rng& seed) {
    static constexpr std::array<const char*, 5> kBalls{ "catapultchargedball on", "catapult spike ball on", "catapult cold ball on",
                                                        "catapult plague ball on", "catapult meteor ball on" };
    return kBalls[seed.next() % kBalls.size()];
}

// The way (0..63) a Vile Child laid `off_x`, `off_y` subtiles from its mother faces: hers where she lays them ahead
// of her, a quarter round, else 0 (FUN_004ae7b0).
[[nodiscard]] constexpr int nest_child_facing(int mother_facing, int off_x, int off_y) {
    constexpr std::array<int, 8> kAcross{ 0, -1, -1, -1, 0, 1, 1, 1 }, kDown{ -1, -1, 0, 1, 1, 1, 0, -1 };
    const auto way = std::size_t((((mother_facing + 4) >> 3) + 6) & 7);
    return off_x == 3 * kAcross[way] && off_y == 3 * kDown[way] ? mother_facing : 0;
}

}  // namespace d2d::rules
