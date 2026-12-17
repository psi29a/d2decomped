// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Five small rules against game.exe (rules_small_cases.inc, tools/emu/rules_small.py): a seed's step
// (FUN_0045c370, Rng::next), a store copy's quality (FUN_00576900, store_quality), a distance round a period
// (FUN_004e4180, sound_ids::around), base + a roll (FUN_00472280, base + Rng(n)) and a merc's resurrection
// (FUN_006637b0, merc_resurrect_cost).
#include <hire.hpp>
#include <rules.hpp>
#include <sound_ids.hpp>
#include <vendor.hpp>

#include <cstdint>
#include <cstdio>
#include <exception>

namespace {

struct SmallCase { int kind; std::uint32_t first, second, third, answer, low, high, base = 0; };

constexpr SmallCase kCases[] = {
#include "rules_small_cases.inc"
};

}  // namespace

int main() try {
    int checked = 0;
    for (const auto& row : kCases) {
        bool same = true;
        if (row.kind == 2) {
            same = std::uint32_t(d2d::rules::sound_ids::around(int(row.first), int(row.second), int(row.third))) == row.answer;
        } else if (row.kind == 4) {
            same = std::uint32_t(d2d::rules::merc_resurrect_cost(int(row.first))) == row.answer;
        } else if (row.kind == 3) {
            d2d::rules::Rng seed;
            seed.low = row.first;
            seed.high = row.second;
            same = std::uint32_t(int(row.base) + seed(int(row.third))) == row.answer && seed.low == row.low && seed.high == row.high;
        } else {
            d2d::rules::Rng seed;
            seed.low = row.first;
            seed.high = row.second;
            if (row.kind == 0) seed.next();
            else same = std::uint32_t(d2d::rules::store_quality(seed, int(row.third))) == row.answer;
            same = same && seed.low == row.low && seed.high == row.high;
        }
        if (!same) {
            std::fprintf(stderr, "kind %d (%u, %u, %u): differs from game.exe\n", row.kind, row.first, row.second, row.third);
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d seed steps, store qualities, distances, base rolls and resurrection costs as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_rules_small: %s\n", error.what());
    return 1;
}
