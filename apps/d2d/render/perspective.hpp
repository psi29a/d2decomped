// SPDX-License-Identifier: GPL-3.0-or-later
// The Perspective option: the flat view's pictures leaned back under a camera (rules/world/perspective.hpp). The world
// is listed flat as ever, each draw then given the Warp that puts it in place.
#pragma once

#include "render/draw_list.hpp"

#include <array>

namespace d2d::client {

// Video Options' Perspective (d2d.cfg `perspective`), and whether a GPU paints the game: only one has the time for it.
inline bool g_perspective = false, g_perspective_offered = false;
[[nodiscard]] inline bool perspective_on() { return g_perspective && g_perspective_offered; }

struct Placed { int x = 0, y = 0, scale = 0x100; };

// This frame's camera on a view `screen_w` wide. With the option off every spot stays where it is.
class Perspective {
public:
    explicit Perspective(int screen_w);
    [[nodiscard]] bool on() const { return on_; }
    // Where a unit whose feet are at a flat screen spot is drawn; `tall` as rules::project_unit's.
    [[nodiscard]] Placed unit(int flat_x, int flat_y, bool tall = false) const;
    // The same for feet so many cells from the player.
    [[nodiscard]] Placed at(float cells_x, float cells_y) const;
    // Whether a unit there is drawn at all.
    [[nodiscard]] bool reaches(int flat_x, int flat_y) const;
    // A spot of the floor.
    [[nodiscard]] Placed floor(int flat_x, int flat_y) const;
    [[nodiscard]] std::array<int, 2> cursor(int mouse_x, int mouse_y) const;

    // What draws take to lie on the ground `height` up, to stand as a wall of a DT1 `direction` on a cell's corner at a
    // flat spot, or to stand as a unit does; `lying` its cel on the ground instead.
    [[nodiscard]] const Warp* ground(DrawList& list, int height = 0) const;
    [[nodiscard]] const Warp* wall(DrawList& list, int direction, int corner_x, int corner_y) const;
    [[nodiscard]] static const Warp* standing(DrawList& list, int flat_x, int flat_y, Placed placed);
    [[nodiscard]] const Warp* lying(DrawList& list) const;

private:
    [[nodiscard]] Warp::Plane plane(double foot, double along, double down, int middle_y) const;
    bool on_;
    int screen_w_, middle_x_;
};

}  // namespace d2d::client
