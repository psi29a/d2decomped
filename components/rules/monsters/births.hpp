// SPDX-License-Identifier: GPL-3.0-or-later
// What a client puts on a monster as it's born (FUN_004656c0, by its MonStats row; tools/emu/monster_births.py).
#pragma once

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

}  // namespace d2d::rules
