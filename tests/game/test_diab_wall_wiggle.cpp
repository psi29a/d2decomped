// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Diablo's firestorm wall makers (FUN_005cd110): 77 frames at most, seeded {target x + index, 666}, a wiggle on
// 20+ of 100 and a straight path under it. The cases are game.exe's answers (tools/emu/monsk_missile_casts.py);
// the real missile_fly on an open level.

#include <ai/units.hpp>
#include <level.hpp>
#include <missile_flight.hpp>
#include <monsters.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct WallCase { int target_x, index, frames, frames_after, wiggles; };

#include "../diab_wall_wiggle_cases.inc"

constexpr int kAway = 30, kRow = 100;                             // the maker starts 30 subtiles west of its target

// A subtile's centre in cells.
float centre(int subtile) { return (float(subtile) + 0.5f) / 5.f; }

// A maker flown its first frame: `bolt` -1 for the same flight without the wall's doing.
Missile fly(const Level& level, const WallCase& wall, int bolt) {
    constexpr std::uint32_t born = 4000;
    Missile maker{ nullptr, centre(wall.target_x - kAway), centre(kRow), 6, 0, 0, born, born + std::uint32_t(wall.frames) * 40, d2d::rules::MonStats{} };
    maker.aim_at = { centre(wall.target_x), centre(kRow) };
    maker.bolt = bolt;
    maker.wall_maker = bolt >= 0;
    static_cast<void>(missile_fly(level, maker, [](float, float) { return std::vector<std::array<int, 4>>{}; }));   // off its rooms: no matter here
    return maker;
}

}  // namespace

int main() try {
    const Level level;
    for (const auto& wall : kWallCases) {
        assert(wall.index >= 0 && wall.index < 64 && wall.frames > 0 && wall.frames <= 1000);
        const auto made = fly(level, wall, wall.index), plain = fly(level, wall, -1);
        assert(int(made.dies - made.born) / 40 == wall.frames_after);
        const bool wiggled = made.flight.points != plain.flight.points;
        if (wiggled != (wall.wiggles != 0)) {
            std::printf("target x %d, maker %d: wiggles %d, game.exe's %d\n", wall.target_x, wall.index, int(wiggled), wall.wiggles);
            return 1;
        }
    }
    std::puts("OK: the wall's makers keep game.exe's frames and wiggle when it does");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_diab_wall_wiggle: %s\n", error.what());
    return 1;
}
