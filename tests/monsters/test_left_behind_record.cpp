// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// What of a monster's AI comes back with it from a put-away room's record (rules::back_from_record), against
// game.exe 1.14d's own FUN_00541fe0 and FUN_00541e20 (tools/emu/left_behind.py).
#include <left_behind.hpp>

#include <array>
#include <cassert>
#include <cstdio>
#include <exception>
#include <iterator>

namespace {

struct Case { int row, base, word1, word2, word3, no_exp, no_drop, word1_after, word2_after, word3_after, no_exp_after, no_drop_after; };
constexpr Case kCases[] = {
#include "left_behind_cases.inc"
};

}  // namespace

int main() try {
    int bad = 0;
    for (const auto& one : kCases) {
        const auto back = d2d::rules::back_from_record({ one.row, one.base, { one.word1, one.word2, one.word3 }, one.no_exp != 0, one.no_drop != 0 });
        const std::array<int, 3> want{ one.word1_after, one.word2_after, one.word3_after };
        if (back.scratch == want && back.no_exp == (one.no_exp_after != 0) && back.no_drop == (one.no_drop_after != 0)) continue;
        if (++bad <= 10)
            std::printf("row %d base %d: d2d %d %d %d %d %d, game.exe %d %d %d %d %d\n", one.row, one.base, back.scratch[0], back.scratch[1], back.scratch[2],
                        int(back.no_exp), int(back.no_drop), want[0], want[1], want[2], one.no_exp_after, one.no_drop_after);
    }
    assert(bad == 0);
    std::printf("OK: %zu monsters as game.exe has them back\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_left_behind_record: %s\n", error.what());
    return 1;
}
