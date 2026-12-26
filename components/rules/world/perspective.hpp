// SPDX-License-Identifier: GPL-3.0-or-later
// The Perspective option's camera (Glide and Direct3D): where a spot of the ground lands on the screen, and how large
// a unit standing there is drawn (docs/research/re/video-drivers.md "Perspective").
#pragma once

#include <array>

namespace d2d::rules {

// A spot is its distance from the player in 16.16 subtiles; a point is its distance from the screen's middle in pixels.
struct Projected { int x = 0, y = 0; };
struct ProjectedUnit { Projected feet; int scale = 0x100; };   // 0x100: its cels' own size

[[nodiscard]] Projected project_ground(int spot_x, int spot_y, int height);
// `tall`: an object whose OrderFlag is 2.
[[nodiscard]] ProjectedUnit project_unit(int spot_x, int spot_y, bool tall);
// Farther than this from the player, either way, a unit isn't drawn.
[[nodiscard]] bool projected_at_all(int spot_x, int spot_y);

// The cursor back on the flat view, where everything is picked. `width` the screen's.
[[nodiscard]] std::array<int, 2> flat_cursor(int mouse_x, int mouse_y, int width);

// The same camera as a plane's: a flat picture's point (x, y) off the ground's middle, whose foot on the ground is at
// y = foot + along * x + down * y, lands at (row 0, row 1) / row 2 of what these give for (x, y, 1).
using Projection = std::array<double, 9>;
[[nodiscard]] Projection plane_projection(double foot, double along, double down);

}  // namespace d2d::rules
