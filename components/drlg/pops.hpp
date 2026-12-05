// SPDX-License-Identifier: GPL-3.0-or-later
// A preset's roof-pop zones (LvlPrest Pops): the hidden marker walls of its
// DS1 that name a rect and the roof style the client hides while the player
// stands in it. docs/research/re/walls.md "Roofs pop".
#pragma once

#include <ds1.hpp>

#include <vector>

namespace d2d::drlg {

// One zone: its id (players in zones of one id hide each other's roofs), the
// DT1 style it hides, and its rect in the level's tiles.
struct PopZone {
    int id = 0, roof = 0;
    int x = 0, y = 0, width = 0, height = 0;
};

// The zones of a preset whose DS1 is `map`, placed at (origin_x, origin_y),
// in the order game.exe lists them.
[[nodiscard]] std::vector<PopZone> pop_zones(const d2d::ds1::Map& map, int origin_x, int origin_y);

}  // namespace d2d::drlg
