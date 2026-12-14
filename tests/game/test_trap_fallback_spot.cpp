// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// FUN_0064e840's box path, a chest trap's fallback spot when its own subtile is refused
// (objects.cpp "trap_fallback_spot", objects.md "Trap monsters"): an expanding square-ring
// search, ring r = 1..49, each ring's Y-offsets then X-offsets ascending over {-r, -r+2, .., r-2}
// (Y outer, X inner), the first candidate clear under mask 0x3f11 on the level's static grid and of units.
// Checked against real Game.exe's call log by tools/emu/trap_fallback_spot.py. No game data.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <level.hpp>
#include <npc.hpp>
#include <world/internal.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <optional>
#include <utility>

using namespace d2d::game;

namespace {

constexpr std::uint16_t kMask = 0x3f11;
constexpr int kMapCells = 24;                           // 120x120 subtiles: covers ring 49 from (60, 60)
constexpr int kOrigin = 60;
const Crowd kNobody;

Level make_level() {
    Level area;
    area.id = 2;
    area.ds1 = d2d::ds1::Map(kMapCells, kMapCells, 1, 1);
    area.walk.assign(std::size_t(kMapCells * 5) * std::size_t(kMapCells * 5), kMask);   // every cell blocked
    area.rooms.push_back({ .x = 0, .y = 0, .width = kMapCells, .height = kMapCells });
    return area;
}

void clear_box(Level& area, int at_x, int at_y) {
    for (int cy = at_y - 1; cy <= at_y; ++cy)
        for (int cx = at_x - 1; cx <= at_x; ++cx)
            area.walk[std::size_t(cy) * std::size_t(kMapCells * 5) + std::size_t(cx)] = 0;
}

}  // namespace

int main() try {
    // Ring 3's Y-outer/X-inner order: a transpose pair at {m, i} of {-1, 1} against {1, -1},
    // equidistant from the origin. The one Y-major order finds first is {x + 1, y - 1}.
    {
        Level area = make_level();
        clear_box(area, kOrigin + 1, kOrigin - 1);   // {m = -1, i = 1}
        clear_box(area, kOrigin - 1, kOrigin + 1);   // {m = 1, i = -1}
        const auto found = trap_fallback_spot(area, kNobody, kOrigin, kOrigin, kMask);
        assert(found && *found == std::pair(kOrigin + 1, kOrigin - 1));
    }

    // Ring 1's single cell ({m, i} = {-1, -1}) wins over a ring 4 one ({m, i} = {0, 2}).
    {
        Level area = make_level();
        clear_box(area, kOrigin - 1, kOrigin - 1);
        clear_box(area, kOrigin + 2, kOrigin);
        const auto found = trap_fallback_spot(area, kNobody, kOrigin, kOrigin, kMask);
        assert(found && *found == std::pair(kOrigin - 1, kOrigin - 1));
    }

    // Nothing clear out to the ring bound: no spot.
    {
        Level area = make_level();
        assert(!trap_fallback_spot(area, kNobody, kOrigin, kOrigin, kMask));
    }

    // Near a corner, several rings' candidates fall off the level's own grid (no neighbour covers
    // them, so they count as blocked, same as game.exe's 0x27); the search must skip past those
    // and still land on the first legitimately in-bounds clear box, not treat the edge as clear.
    {
        Level area = make_level();
        clear_box(area, 3, 1);                         // {m = 0, i = 2}, ring 4; rings 1-3's own candidates are off-grid or left blocked
        const auto found = trap_fallback_spot(area, kNobody, 1, 1, kMask);
        assert(found && *found == std::pair(3, 1));
    }

    // A unit standing in the first clear box (its stamp in 0x3f11's bits, as game.exe's grid word holds it)
    // refuses it: the search goes on to the next.
    {
        Level area = make_level();
        clear_box(area, kOrigin - 1, kOrigin - 1);
        clear_box(area, kOrigin + 2, kOrigin);
        const UnitState standing{ .x = Fine::centre(kOrigin - 1), .y = Fine::centre(kOrigin - 1), .shape = UnitShape{ 1, 2, 0x1c09 } };
        Crowd crowd;
        crowd.units.push_back(&standing);
        const auto found = trap_fallback_spot(area, crowd, kOrigin, kOrigin, kMask);
        assert(found && *found == std::pair(kOrigin + 2, kOrigin));
    }

    std::puts("ok: trap_fallback_spot's ring order and box test match Game.exe (FUN_0064e840)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_trap_fallback_spot: %s\n", error.what());
    return 1;
}
