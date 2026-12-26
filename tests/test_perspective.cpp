// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules game palette font dc6
// test-sources: apps/d2d/render/draw_list.cpp apps/d2d/render/perspective.cpp
// test-includes: apps/d2d
// The Perspective option's camera against game.exe's own runs (perspective_cases.inc, tools/emu/perspective.py), and
// the warps that lean a flat picture back by it.
#include "common.hpp"
#include "render/draw_list.hpp"
#include "render/perspective.hpp"
#include "screen.hpp"

#include <palette.hpp>
#include <perspective.hpp>

#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <format>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace {

struct GroundCase { int x, y, height, at_x, at_y; };
struct UnitCase { int x, y, tall, at_x, at_y, size; };
struct CursorCase { int width, x, y, flat_x, flat_y; };

#include "perspective_cases.inc"

using d2d::client::Perspective;
using d2d::client::Warp;

void check(bool right, const std::string& what) { if (!right) throw std::runtime_error(what); }

// Where a warp's plane puts a flat point.
std::array<double, 2> put(const Warp::Plane& plane, double x, double y) {
    const auto& row = plane.from_flat;
    const double over = row[6] * x + row[7] * y + row[8];
    return { (row[0] * x + row[1] * y + row[2]) / over, (row[3] * x + row[4] * y + row[5]) / over };
}

bool close(std::array<double, 2> left, double x, double y, double off) { return std::abs(left[0] - x) <= off && std::abs(left[1] - y) <= off; }

}  // namespace

int main() try {
    for (const auto& ground : kGround) {
        const auto point = d2d::rules::project_ground(ground.x, ground.y, ground.height);
        check(point.x == ground.at_x && point.y == ground.at_y, std::format("ground {},{} up {}: {},{}, game.exe {},{}", ground.x, ground.y, ground.height, point.x, point.y, ground.at_x, ground.at_y));
    }
    for (const auto& unit : kUnits) {
        const auto [feet, size] = d2d::rules::project_unit(unit.x, unit.y, unit.tall != 0);
        check(feet.x == unit.at_x && feet.y == unit.at_y && size == unit.size,
              std::format("unit {},{}: {},{} size {}, game.exe {},{} size {}", unit.x, unit.y, feet.x, feet.y, size, unit.at_x, unit.at_y, unit.size));
    }
    for (const auto& cursor : kCursors)
        check(d2d::rules::flat_cursor(cursor.x, cursor.y, cursor.width) == std::array{ cursor.flat_x, cursor.flat_y }, std::format("cursor {},{} of {}", cursor.x, cursor.y, cursor.width));

    d2d::client::DrawList list;
    check(!Perspective(800).on() && Perspective(800).unit(123, 456).x == 123, "off, a spot stays");
    d2d::client::g_perspective = d2d::client::g_perspective_offered = true;
    const Perspective camera(800);
    const auto* floor = camera.ground(list);
    const auto* roof = camera.ground(list, 80);
    for (const auto& [off_x, off_y] : { std::pair{ 0, 0 }, std::pair{ 200, 120 }, std::pair{ -390, -280 }, std::pair{ 390, 200 }, std::pair{ -64, 32 } }) {
        const int spot_x = (off_x + 2 * off_y) * 0x800, spot_y = (2 * off_y - off_x) * 0x800;
        const int flat_x = 400 + off_x, flat_y = d2d::client::floor_camera_y() + off_y;
        const auto low = d2d::rules::project_ground(spot_x, spot_y, 0), high = d2d::rules::project_ground(spot_x, spot_y, 80);
        check(close(put(floor->planes[0], flat_x, flat_y), 400 + low.x, 300 + low.y, 2.5), std::format("the floor at {},{}", off_x, off_y));
        check(close(put(roof->planes[0], flat_x, flat_y - 80), 400 + high.x, 300 + high.y, 2.5), std::format("a roof at {},{}", off_x, off_y));
        const auto [pixel_x, pixel_y] = put(floor->planes[0], flat_x + .5, flat_y + .5);
        const auto back = floor->flat_at(int(std::floor(pixel_x)), int(std::floor(pixel_y)));
        check(back && std::abs((*back)[0] - flat_x) <= 2 && std::abs((*back)[1] - flat_y) <= 2, "and back");
    }
    // A wall's foot is on the ground, and its two ways meet at the corner.
    for (int direction = 1; direction <= 9; ++direction) {
        const auto* wall = camera.wall(list, direction, 500, 380);
        const bool corner = direction == 3 || direction == 4 || direction == 5 || direction >= 8;
        check(wall->count == (corner ? 3 : 1), std::format("a direction {} wall's planes", direction));
        for (int index = 1; index < wall->count; ++index) {
            const auto& left = wall->planes[std::size_t(index - 1)];
            const auto& right = wall->planes[std::size_t(index)];
            check(left.right == right.left, "no gap between them");
            for (const int flat_y : { 200, 380 }) {
                const auto edge = put(left, left.right, flat_y);
                check(close(put(right, right.left, flat_y), edge[0], edge[1], .01), std::format("a direction {} wall holds together", direction));
            }
        }
        // Its right edge's foot (0x72f3a0's last column) is seen where that spot of the floor is.
        const auto& last = wall->planes[std::size_t(wall->count - 1)];
        const int row = 380 + std::array{ -40, 40, 40, -40, 40, 40, 120, 40, 40 }[std::size_t(direction - 1)];
        const auto on_floor = put(floor->planes[0], 580, row);
        check(close(put(last, 580, row), on_floor[0], on_floor[1], .02), std::format("a direction {} wall's foot", direction));
    }
    // The UI's band of a wide view sees what the whole view does, a side panel open too.
    d2d::client::g_view_width = 1400;
    for (const int side : { 0, 1, 2 }) {
        d2d::client::g_drawn.panel_side = side;
        const auto whole = Perspective(1400).unit(1000, 420), band = Perspective(800).unit(700, 420);
        check(whole.x == band.x + 300 && whole.y == band.y && whole.scale == band.scale, std::format("the band's camera, panel side {}", side));
    }
    d2d::client::g_drawn.panel_side = 0;
    d2d::client::g_view_width = 800;
    const auto left_of_band = Perspective(800).cursor(-100, 300), in_whole = Perspective(1400).cursor(200, 300);
    check(left_of_band[0] == in_whole[0] - 300 && left_of_band[1] == in_whole[1] && left_of_band[0] != -100, "the pointer left of the band");
    check(Perspective(800).cursor(-1, -1) == std::array{ -1, -1 }, "no pointer");
    // Seen or not by where it leans, not where it lies flat.
    const auto seen = [&](int left, int top) {
        const d2d::client::Draw draw{ .width = 20, .height = 10, .left = left, .top = top, .warp = floor };
        const auto box = d2d::client::box_of(draw);
        const bool want = box.right > 0 && box.left < 800 && box.bottom > 0 && box.top < 600;
        check(d2d::client::reaches_screen(draw, 800) == want, std::format("a leaned picture at {},{}", left, top));
        return want;
    };
    check(seen(-40, 60) && !seen(-40, 560) && !seen(-4000, 300), "far off it comes in, near it goes out");
    // Painted: every pixel of a warped cel is its flat one's.
    std::array<d2d::palette::Rgba, 256> colours{};
    for (std::size_t index = 0; index < colours.size(); ++index) colours[index] = { std::uint8_t(index), 0, 0, 0xFF };
    const d2d::palette::Palette palette(colours);
    std::vector<std::uint8_t> cel(std::size_t(160 * 80));
    for (std::size_t index = 0; index < cel.size(); ++index) cel[index] = std::uint8_t(1 + index % 255);
    list.draws.push_back({ .pixels = cel.data(), .width = 160, .height = 80, .left = 420, .top = 330, .palettes = &palette, .warp = floor });
    std::vector<std::uint8_t> frame(std::size_t(800 * 600 * 4), 0xFF);
    d2d::client::paint(frame, list);
    int painted = 0;
    for (int y = 0; y < 600; ++y)
        for (int x = 0; x < 800; ++x) {
            const auto flat = floor->flat_at(x, y);
            const bool inside = flat && (*flat)[0] >= 420 && (*flat)[0] < 580 && (*flat)[1] >= 330 && (*flat)[1] < 410;
            const auto* pixel = &frame[(std::size_t(y) * 800 + std::size_t(x)) * 4];
            const auto want = inside ? cel[std::size_t(((*flat)[1] - 330) * 160 + (*flat)[0] - 420)] : std::uint8_t(0xFF);
            check(pixel[0] == want && pixel[1] == (inside ? 0 : 0xFF), std::format("the pixel at {},{}", x, y));
            painted += inside;
        }
    check(painted > 160 * 80, "nearer the camera, larger");
    std::printf("OK: the camera as game.exe's, and %d pixels leaned back by it\n", painted);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_perspective: %s\n", error.what());
    return 1;
}
