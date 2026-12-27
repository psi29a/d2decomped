// SPDX-License-Identifier: GPL-3.0-or-later
#include "render/perspective.hpp"

#include "common.hpp"
#include "render/draw_list.hpp"
#include "screen.hpp"

#include <panel_view.hpp>
#include <perspective.hpp>

#include <array>
#include <climits>
#include <cmath>
#include <cstddef>

namespace d2d::client {
namespace {

// A flat pixel's way from the player in 16.16 subtiles: 32 pixels across a subtile's two corners, 16 down.
struct Spot { int x, y; };
Spot spot_of(int off_x, int off_y) { return { (off_x + 2 * off_y) * 0x800, (2 * off_y - off_x) * 0x800 }; }

using Matrix = std::array<double, 9>;
Matrix times(const Matrix& left, const Matrix& right) {
    Matrix out{};
    for (std::size_t row = 0; row < 3; ++row)
        for (std::size_t column = 0; column < 3; ++column)
            for (std::size_t term = 0; term < 3; ++term) out[row * 3 + column] += left[row * 3 + term] * right[term * 3 + column];
    return out;
}
Matrix inverse(const Matrix& from) {                         // to a scale, all a projection needs
    return { from[4] * from[8] - from[5] * from[7], from[2] * from[7] - from[1] * from[8], from[1] * from[5] - from[2] * from[4],
             from[5] * from[6] - from[3] * from[8], from[0] * from[8] - from[2] * from[6], from[2] * from[3] - from[0] * from[5],
             from[3] * from[7] - from[4] * from[6], from[1] * from[6] - from[0] * from[7], from[0] * from[4] - from[1] * from[3] };
}
Matrix moved(double by_x, double by_y) { return { 1, 0, by_x, 0, 1, by_y, 0, 0, 1 }; }

Warp::Plane plane_of(const Matrix& onto_screen) {
    const auto back = inverse(onto_screen);
    Warp::Plane out;
    for (std::size_t term = 0; term < 9; ++term) {
        out.from_flat[term] = float(onto_screen[term] / onto_screen[8]);
        out.to_flat[term] = float(back[term] / back[8]);
    }
    return out;
}

// 0x72f3a0 by a wall's direction, 1..9: how high block y 0 is over the ground at each edge of its five 32-pixel
// columns, less the 80 that a wall's blocks count from.
constexpr std::array<std::array<int, 6>, 10> kWallFeet{ {
    { 0, 0, 0, 0, 0, 0 }, { 40, 24, 8, -8, -24, -40 }, { -40, -24, -8, 8, 24, 40 }, { 40, 24, 8, 8, 24, 40 }, { -40, -24, -8, -8, -24, -40 },
    { 40, 24, 8, 8, 24, 40 }, { 120, 104, 88, 72, 56, 40 }, { 40, 56, 72, 88, 104, 120 }, { 40, 56, 72, 72, 56, 40 }, { 40, 56, 72, 72, 56, 40 },
} };

}  // namespace

// The world view's shift under a side panel (FUN_004de260's quarter) moves the camera's middle with it, in the UI's band of it too.
Perspective::Perspective(int screen_w)
    : on_(perspective_on()), screen_w_(screen_w), middle_x_(screen_w / 2 - d2d::rules::panel_view_shift(g_drawn.panel_side, g_view_width)) {}

Placed Perspective::unit(int flat_x, int flat_y, bool tall) const {
    if (!on_) return { flat_x, flat_y };
    const auto spot = spot_of(flat_x - middle_x_, flat_y - camera_screen_y());
    const auto [feet, scale] = d2d::rules::project_unit(spot.x, spot.y, tall);
    return { middle_x_ + feet.x, ui_height() / 2 + feet.y, scale };
}

bool Perspective::reaches(int flat_x, int flat_y) const {
    const auto spot = spot_of(flat_x - middle_x_, flat_y - camera_screen_y());
    return !on_ || d2d::rules::projected_at_all(spot.x, spot.y);
}

Placed Perspective::at(float cells_x, float cells_y) const {
    return unit(screen_w_ / 2 + int(std::lround((cells_x - cells_y) * (kIsoW / 2))), camera_screen_y() + int(std::lround((cells_x + cells_y) * (kIsoH / 2))));
}

Placed Perspective::floor(int flat_x, int flat_y) const {
    if (!on_) return { flat_x, flat_y };
    const auto spot = spot_of(flat_x - middle_x_, flat_y - floor_camera_y());
    const auto point = d2d::rules::project_ground(spot.x, spot.y, 0);
    return { middle_x_ + point.x, ui_height() / 2 + point.y };
}

std::array<int, 2> Perspective::cursor(int mouse_x, int mouse_y) const {
    return on_ && mouse_y >= 0 ? d2d::rules::flat_cursor(mouse_x, mouse_y, screen_w_) : std::array{ mouse_x, mouse_y };
}

Warp::Plane Perspective::plane(double foot, double along, double down, int middle_y) const {
    return plane_of(times(times(moved(middle_x_, ui_height() / 2 - 0x20), d2d::rules::plane_projection(foot, along, down)), moved(-middle_x_, -middle_y)));
}

const Warp* Perspective::ground(DrawList& list, int height) const {
    auto& warp = list.warps.emplace_back();
    warp.planes[0] = plane(height, 0, 1, floor_camera_y());
    return &warp;
}

const Warp* Perspective::lying(DrawList& list) const {
    auto& warp = list.warps.emplace_back();
    warp.planes[0] = plane(0, 0, 1, camera_screen_y());
    return &warp;
}

const Warp* Perspective::wall(DrawList& list, int direction, int corner_x, int corner_y) const {
    auto& warp = list.warps.emplace_back();
    warp.count = 0;
    const auto& feet = kWallFeet[direction >= 0 && direction < int(kWallFeet.size()) ? std::size_t(direction) : 0U];
    int slope = INT_MAX;
    for (std::size_t column = 0; column < 5; ++column) {
        const int left = corner_x - kIsoW / 2 + int(column) * 32, rise = feet[column + 1] - feet[column];
        if (rise != slope) {                               // a corner's walls lean two ways, and its middle column stands square
            slope = rise;
            const double along = rise / 32., foot = corner_y - floor_camera_y() + feet[column] - along * (left - middle_x_);
            auto& next = warp.planes[std::size_t(warp.count++)];
            next = plane(foot, along, 0, floor_camera_y());
            next.left = left;
        }
        warp.planes[std::size_t(warp.count - 1)].right = left + 32;
    }
    return &warp;
}

const Warp* Perspective::standing(DrawList& list, int flat_x, int flat_y, Placed placed) {
    auto& warp = list.warps.emplace_back();
    const double size = placed.scale / 256.;
    warp.planes[0] = plane_of({ size, 0, placed.x - size * flat_x, 0, size, placed.y - size * flat_y, 0, 0, 1 });
    return &warp;
}

}  // namespace d2d::client
