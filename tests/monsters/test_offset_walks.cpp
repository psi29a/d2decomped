// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The random walks FUN_005df400 (about the unit: rules::PetFollow::wander)
// and FUN_005df680 (about the target: rules::think_wander):
// tests/offset_walks_cases.inc holds game.exe's offset and seed
// (tools/emu/offset_walks.py); d2d's must be the same.

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <merc.hpp>
#include <monsters.hpp>
#include <pets.hpp>
#include <rules.hpp>
#include <sstream>
#include <string>

namespace {

const char* const kCases[] = {
#include "offset_walks_cases.inc"
};

// One case line: d2d's answer must be game.exe's (FUN_005df400 / FUN_005df680).
void replay(const std::string& line) {
    std::istringstream fields(line);
    int walk = 0, reach = 0, x = 0, y = 0, off_x = 0, off_y = 0;
    std::uint32_t low = 0, high = 0, want_low = 0, want_high = 0;
    std::string bar, other_bar;
    fields >> walk >> reach >> x >> y >> low >> high >> bar >> off_x >> off_y >> other_bar >> want_low >> want_high;
    assert(fields && bar == "|" && other_bar == "|" && reach >= 0 && reach <= 255);
    d2d::rules::Rng seed{ 1 };
    seed.low = low;
    seed.high = high;
    if (walk == 680) {
        const auto got = d2d::rules::think_wander(seed, reach);
        assert(got.x == off_x && got.y == off_y);
    } else {
        const d2d::rules::PetView view{};
        auto area_at = [](int, int, int, int) { return 0; };
        int moves = 0;
        auto try_move = [&](const d2d::rules::MercMove& move) {
            assert(move.x == x + off_x && move.y == y + off_y);
            ++moves;
            return true;
        };
        d2d::rules::PetFollow follow(view, seed, area_at, try_move);
        follow.wander(x, y, reach);
        assert(moves == 1);
    }
    assert(seed.low == want_low && seed.high == want_high);
}

}  // namespace

// Every committed case (FUN_005df400 / FUN_005df680).
int main() try {
    for (const char* line : kCases) replay(line);
    std::printf("ok: %zu walks\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_offset_walks: %s\n", error.what());
    return 1;
}
