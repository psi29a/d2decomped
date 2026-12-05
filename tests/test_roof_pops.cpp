// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Roof pops (walls.md "Roofs pop"): a preset's hidden orientation-10/11
// markers of style 8..29 make zones (FUN_00667970 -> FUN_00666e00), and a
// player standing in one hides the roof style it names inside it, a tile out
// each way, with every zone of the same id (FUN_006671e0 -> FUN_00667060).
// Lut Gholein's palace laid out by hand. No game data.
#include <ds1.hpp>
#include <dt1.hpp>
#include <level.hpp>
#include <pops.hpp>
#include <roof_pops.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

using d2d::game::Level;
using d2d::game::RoofPops;

namespace {

// A marker wall: orientation 10, `style`, `sequence` (the roof style), hidden as LutN.ds1's are.
void marker(d2d::ds1::Map& map, std::size_t layer, int x, int y, int style, int sequence) {
    auto& cell = map.walls()[layer].cells[std::size_t(y) * std::size_t(map.width()) + std::size_t(x)];
    cell.wall_type = 10;
    cell.style = std::uint8_t(style);
    cell.sequence = std::uint8_t(sequence);
    cell.hidden = true;
}

void zones_from_markers() {
    d2d::ds1::Map map(41, 41, 2, 1);
    marker(map, 1, 24, 3, 8, 8);                  // the tavern: hides roof style 8
    marker(map, 1, 30, 9, 8, 8);
    marker(map, 1, 10, 27, 13, 13);               // the palace: hides the dome, style 13
    marker(map, 1, 13, 31, 13, 13);
    marker(map, 1, 17, 33, 12, 13);               // its stairs, the corners the other way round
    marker(map, 1, 15, 35, 12, 13);
    marker(map, 0, 5, 5, 20, 3);                  // a style seen once: its second corner stays (0, 0)
    marker(map, 0, 40, 40, 9, 9);                 // the last row and column aren't scanned
    marker(map, 0, 2, 2, 7, 1);                   // a warp's style (< 8) isn't a zone
    map.walls()[0].cells[std::size_t(6 * 41 + 6)].style = 21;   // style 21, but a floor marker (orientation 0)
    const auto zones = d2d::drlg::pop_zones(map, 100, 200);
    assert(zones.size() == 4);
    // Layer 0 first: style 20 (id 4) from (0, 0) to (5, 5).
    assert(zones[0].id == 4 && zones[0].roof == 3 && zones[0].x == 100 && zones[0].y == 200 && zones[0].width == 6 && zones[0].height == 6);
    assert(zones[1].id == 1 && zones[1].roof == 8 && zones[1].x == 124 && zones[1].y == 203 && zones[1].width == 7 && zones[1].height == 7);
    assert(zones[2].id == 2 && zones[2].roof == 13 && zones[2].x == 110 && zones[2].y == 227 && zones[2].width == 4 && zones[2].height == 5);
    assert(zones[3].id == 2 && zones[3].roof == 13 && zones[3].x == 115 && zones[3].y == 233 && zones[3].width == 3 && zones[3].height == 3);
}

struct Town {
    std::array<d2d::dt1::Tile, 3> dt1{};          // style 13 (the dome), 8 (the tavern roof), 11 (a palace wall)
    Level level;
    std::vector<RoofPops::NearRoom> around;
    std::vector<std::pair<std::uint32_t, std::size_t>> tiles;   // (cell, pick) by name below
    enum Name { kDome, kDomeEdge, kDomeOut, kKept, kInner, kLower, kTavern };

    Town() {
        dt1[0].style = 13; dt1[1].style = 8; dt1[2].style = 11;
        level.ds1 = d2d::ds1::Map(41, 41, 1, 1);
        level.picks.assign(41 * 41, {});
        level.room_tiles.assign(1, {});
        level.room_pops.assign(1, 0);
        level.pop_presets.push_back({ 0, { { 2, 13, 10, 27, 4, 5 }, { 2, 13, 15, 33, 3, 3 }, { 1, 8, 24, 3, 7, 7 } } });
        add(12, 29, 15, 0, 0);                    // kDome: in the palace's rect
        add(9, 26, 15, 0, 0);                     // kDomeEdge: a tile out of it, in the grown rect
        add(8, 29, 15, 0, 0);                     // kDomeOut: two out
        add(11, 28, 15, 0, Level::kPopNever);     // kKept: bit 28, never pops
        add(11, 28, 2, 2, Level::kPopShown);      // kInner: bit 26, hidden till the player's inside
        add(12, 30, 17, 0, 0);                    // kLower: a lower wall of the dome's style
        add(26, 5, 15, 1, 0);                     // kTavern
        around.emplace_back(&level, 0);
    }
    void add(int x, int y, int orient, std::size_t style, std::uint8_t pops) {
        const auto cell = std::uint32_t(y * 41 + x);
        auto& picks = level.picks[cell];
        picks.push_back({ 0, std::uint8_t(orient), &dt1[style] });
        picks.back().pops = pops;
        level.room_tiles[0][1].push_back({ cell, std::uint16_t(picks.size() - 1) });
        tiles.emplace_back(cell, picks.size() - 1);
    }
    [[nodiscard]] bool hidden(const RoofPops& pops, Name name, std::uint32_t now) const {
        const auto [cell, index] = tiles[std::size_t(name)];
        return pops.hidden(level, cell, index, level.picks[cell][index], now);
    }
};

void palace() {
    Town town;
    RoofPops pops;
    // Outside every zone: every roof drawn, the inner wall hidden (flag 0x20c as the DRLG makes it).
    pops.moved(town.level, 0, 2, 2, town.around, true, 1000);
    for (const auto name : { Town::kDome, Town::kDomeEdge, Town::kDomeOut, Town::kKept, Town::kLower, Town::kTavern }) assert(!town.hidden(pops, name, 1000));
    assert(town.hidden(pops, Town::kInner, 1000));
    // In the palace (tile 11, 28): the dome goes in its rect and a tile past it, at once (the software path's
    // alpha snaps to 0); not two out, not bit 28's, not the lower wall's, not the tavern's. The inner wall shows.
    pops.moved(town.level, 0, 57, 142, town.around, false, 2000);
    assert(town.hidden(pops, Town::kDome, 2000) && town.hidden(pops, Town::kDomeEdge, 2000));
    assert(!town.hidden(pops, Town::kDomeOut, 2000) && !town.hidden(pops, Town::kKept, 2000) && !town.hidden(pops, Town::kLower, 2000));
    assert(!town.hidden(pops, Town::kTavern, 2000) && !town.hidden(pops, Town::kInner, 2000));
    // Down the stairs (zone 12, the same id 2): the dome stays gone.
    pops.moved(town.level, 0, 80, 170, town.around, false, 2100);
    assert(town.hidden(pops, Town::kDome, 2100) && !town.hidden(pops, Town::kInner, 2100));
    // Into the tavern: the dome back, the tavern's roof gone; the inner wall hides again 500 ms on.
    pops.moved(town.level, 0, 130, 25, town.around, false, 3000);
    assert(!town.hidden(pops, Town::kDome, 3000) && !town.hidden(pops, Town::kDomeEdge, 3000) && town.hidden(pops, Town::kTavern, 3000));
    assert(!town.hidden(pops, Town::kInner, 3499) && town.hidden(pops, Town::kInner, 3500));
    // Out in the street: the tavern's roof back.
    pops.moved(town.level, 0, 2, 2, town.around, false, 4000);
    assert(!town.hidden(pops, Town::kTavern, 4000) && !town.hidden(pops, Town::kDome, 4000));
}

void pop_pad() {
    // PopPad -4 (the Act 3 slums, Harrogath): the zone four subtiles short on its right and bottom.
    Town town;
    town.level.pop_presets[0].pad = -4;
    RoofPops pops;
    pops.moved(town.level, 0, 69, 140, town.around, true, 1000);          // x 70 - 4 = 66 is past the palace's
    assert(!town.hidden(pops, Town::kDome, 1000));
    pops.moved(town.level, 0, 65, 140, town.around, false, 1100);
    assert(town.hidden(pops, Town::kDome, 1100));
    // A room with no preset or no pops: nothing changes.
    RoofPops other;
    town.level.room_pops[0] = -1;
    other.moved(town.level, 0, 57, 142, town.around, true, 1000);
    assert(!town.hidden(other, Town::kDome, 1000) && town.hidden(other, Town::kInner, 1000));
}

}  // namespace

int main() try {
    zones_from_markers();
    palace();
    pop_pad();
    std::puts("OK: pop zones from the markers; a roof pops while the player stands in a zone of its id");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_roof_pops: %s\n", error.what());
    return 1;
}
