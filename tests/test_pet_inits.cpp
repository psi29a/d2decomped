// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Three pets' AI inits against game.exe on random control words (pet_inits_cases.inc, tools/emu/pet_inits.py):
// the sentries' (FUN_005ea290, rules::sentry_init), Vines' and CycleOfLife's (FUN_005ec6a0, rules::vine_init) and
// the Blade Sentinel's (FUN_005ea510, rules::blade_sentinel_init); the words they leave alone stay.
#include <pets.hpp>

#include <array>
#include <cstdint>
#include <cstdio>
#include <exception>

namespace {

struct InitCase { std::uint32_t kind, frame, before0, before1, before2, after0, after1, after2; };

constexpr InitCase kCases[] = {
#include "pet_inits_cases.inc"
};

}  // namespace

int main() try {
    int checked = 0;
    for (const auto& row : kCases) {
        std::array<int, 3> ctrl{ int(row.before0), int(row.before1), int(row.before2) };
        if (row.kind == 0) d2d::rules::sentry_init(ctrl, int(row.frame));
        else if (row.kind == 1) d2d::rules::vine_init(ctrl);
        else ctrl = d2d::rules::blade_sentinel_init();
        const std::array<int, 3> want{ int(row.after0), int(row.after1), int(row.after2) };
        if (ctrl != want) {
            std::fprintf(stderr, "kind %u frame %u: d2d %d %d %d, game.exe %d %d %d\n", row.kind, row.frame, ctrl[0], ctrl[1], ctrl[2], want[0], want[1], want[2]);
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d pet inits as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pet_inits: %s\n", error.what());
    return 1;
}
