// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Charge's and Whirlwind's copies against game.exe's (unit_copies_cases.inc: tools/emu/unit_copies.py inc).

#include <unit_copies.hpp>

#include <cstddef>
#include <cstdio>
#include <exception>
#include <vector>

int main() try {
    struct Copy { int before, x, y, frame, facing; };
    struct Case { int skill, way_x, way_y, held, frame, facing; std::vector<Copy> copies; };
    const std::vector<Case> cases{
#include "unit_copies_cases.inc"
    };
    int differ = 0;
    for (const auto& given : cases) {
        const auto copies = given.skill == 76 ? d2d::rules::whirl_copies(given.facing) : d2d::rules::charge_copies(given.way_x, given.way_y, given.held);
        bool same = copies.size() == given.copies.size();
        for (std::size_t index = 0; same && index < copies.size(); ++index) {
            const auto& made = copies[index];
            const auto& wanted = given.copies[index];
            const int frame = (given.frame - made.frames_back + 8) % 8, facing = made.facing < 0 ? given.facing : made.facing;
            same = made.before == (wanted.before != 0) && made.x == wanted.x && made.y == wanted.y && frame == wanted.frame && facing == wanted.facing;
        }
        if (same) continue;
        ++differ;
        std::printf("skill %d way %d,%d held %d frame %d facing %d\n", given.skill, given.way_x, given.way_y, given.held, given.frame, given.facing);
    }
    std::printf("%zu cases, %d differ\n", cases.size(), differ);
    return differ == 0 && !cases.empty() ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_unit_copies: %s\n", error.what());
    return 1;
}
