// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Concentration's influence on a Blessed Hammer (FUN_005d0040): the missile's magic min and max by 100 + influence
// percent, the product in 32 bits, when the influence isn't 0. rules::influenced against game.exe's answers
// (tools/emu/hammer_do.py). Needs no game data.

#include <combat.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <iterator>

namespace {

struct Case { int influence, low, high, want_low, want_high; };
constexpr Case kCases[] = {
#include "hammer_do_cases.inc"
};

}  // namespace

int main() try {
    for (const auto& row : kCases) {
        const auto scaled = d2d::rules::influenced({ .etype = 4, .elo = row.low, .ehi = row.high }, row.influence);
        assert(scaled.elo == row.want_low);
        assert(scaled.ehi == row.want_high);
    }
    std::printf("hammer do: %zu cases\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
