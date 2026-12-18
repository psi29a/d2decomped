// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: dcc font game
// test-includes: apps/d2d
// Three small helpers against game.exe (small_helpers_cases.inc, tools/emu/small_helpers.py): a point to screen
// pixels (FUN_00643290, client::pair_project), a unique's found bit (FUN_005564a0, rules::unique_found, the field
// rebuilt from the kind 3 rows: bit row & 31 of word row >> 5) and a damage label by EType (FUN_004e6f60,
// etype_label).
#include "render/overhead.hpp"

#include <item_gen.hpp>
#include <skill_text.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <vector>

namespace {

struct HelperCase { int kind, first, second, answer, second_answer; };

constexpr HelperCase kCases[] = {
#include "small_helpers_cases.inc"
};

}  // namespace

int main() try {
    std::vector<bool> found(129 * 32);
    for (const auto& row : kCases)
        if (row.kind == 3) {
            const std::uint32_t word = std::uint32_t(row.answer) | std::uint32_t(row.second_answer) << 31;
            for (int bit = 0; bit < 32; ++bit) found[std::size_t(row.first * 32 + bit)] = (word >> bit & 1) != 0;
        }
    int checked = 0;
    for (const auto& row : kCases) {
        bool same = true;
        if (row.kind == 0) {
            const auto [screen_x, screen_y] = d2d::client::pair_project(row.first, row.second);
            same = screen_x == row.answer && screen_y == row.second_answer;
        } else if (row.kind == 1) {
            same = d2d::rules::unique_found(found, row.first) == (row.answer != 0);
        } else if (row.kind == 2) {
            same = int(d2d::game::skill_text::etype_label(row.first)) == row.answer;
        }
        if (!same) {
            std::fprintf(stderr, "kind %d (%d, %d): differs from game.exe (%d, %d)\n", row.kind, row.first, row.second, row.answer, row.second_answer);
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d projections, found bits and labels as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_small_helpers: %s\n", error.what());
    return 1;
}
