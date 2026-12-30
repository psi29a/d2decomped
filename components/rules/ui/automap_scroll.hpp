// SPDX-License-Identifier: GPL-3.0-or-later
// Where the automap scrolls: its cels and marks draw at (px / div -
// scroll.x, py / div - scroll.y) (FUN_00459700, after FUN_0045b440 and
// FUN_00457640; docs/research/re/automap.md "Drawing"). Checked against
// game.exe in tools/emu/automap_scroll.py. And which units the view
// draws, which is what puts an object's icon on the map.
#pragma once

#include <array>
#include <cstddef>

namespace d2d::rules {

struct AutomapScroll { int x, y; };

// The mini map's top left corner (FUN_00457520): right, or left under the portraits.
constexpr std::array<int, 2> automap_mini_corner(int width, bool on_left, bool portraits) {
    return { on_left ? 0 : width * 2 / 3, on_left ? (portraits ? 0x60 : 0) : 0x4e };
}

// Whether FUN_0045a860 marks a unit whose mark would be at (x, y): the whole
// screen and 16 more left and above, or a third of it at the mini corner, 8 more left.
constexpr bool automap_mark_shown(int x, int y, int width, int height, bool mini, bool on_left, bool portraits) {
    if (!mini) return x >= -16 && x <= width && y >= -16 && y <= height;
    const auto [box_x, box_y] = automap_mini_corner(width, on_left, portraits);
    return x >= box_x - 8 && x <= box_x + width / 3 && y >= box_y && y <= box_y + height / 3;
}

// Whether FUN_00459440 draws a cel of cel file `file` (0 MaxiMap, 1..3 a
// miniature) whose anchor, its bottom left, is (x, y): inside the map's area
// (the screen less 40 rows, or a third of it at the mini corner) widened by
// that file's margins.
constexpr bool automap_cel_shown(int x, int y, int file, int width, int height, bool mini, bool on_left, bool portraits) {
    constexpr std::array<int, 4> kMarginX{ 0x10, 0xa0, 0x88, 0xb4 }, kMarginY{ 0x20, 0x64, 0x5a, 0xaa };
    const auto [box_x, box_y] = mini ? automap_mini_corner(width, on_left, portraits) : std::array<int, 2>{ 0, 0 };
    const int area_w = mini ? width / 3 : width, area_h = mini ? (height - 40) / 3 : height - 40;
    const int margin_x = mini && file == 0 ? 8 : kMarginX[std::size_t(file)], margin_y = mini && file == 0 ? 0x10 : kMarginY[std::size_t(file)];
    return x >= box_x - margin_x && x <= box_x + area_w + margin_x && y >= box_y - margin_y && y <= box_y + area_h + margin_y;
}

// `client_x` / `client_y`: the player's client px; `width` x `height` the
// screen; `mini` the small map (divisor 20) in its corner, `on_left` the
// left one, `portraits` up; `side` 1 / 2 a side panel open (FUN_0045ae90),
// which moves the full map a quarter screen.
constexpr AutomapScroll automap_scroll(int client_x, int client_y, int width, int height, bool mini, bool on_left, bool portraits,
                                       int side) {
    const int divisor = mini ? 20 : 10;
    const auto [box_x, box_y] = automap_mini_corner(width, on_left, portraits);
    const int offset_x = mini ? width / 3 - box_x - 0x10 : 0, offset_y = mini ? height / 3 - box_y - 0x10 : 0;   // 0x7a5188 / 0x7a518c
    const int shift = mini ? 0 : side == 1 ? -(width / 4) : side == 2 ? width / 4 : 0;
    // The view's top left (0x7a520c / 0x7a5208): the player less half the
    // screen, y 16 lower; then less half the screen again (0x7a5220 = width,
    // 0x7a521c = height - 40) over the divisor. Full size the player's cell
    // lands on their feet, (400, 294) at 800 x 600.
    const int view_left = client_x - width / 2, view_top = client_y - height / 2 + 0x10;
    return { view_left / divisor - width / 2 - shift + 0x28 + offset_x, view_top / divisor - (height - 40) / 2 + 0xf + offset_y };
}

// A client px coordinate's tile (FUN_00643340: 2y + x for x, 2y - x for
// y, over 160; one less below zero, an exact multiple too).
constexpr int client_tile(int value) { return value < 0 ? value / 160 - 1 : value / 160; }

// The grid slot of cell (x, y)'s wall (FUN_004dd7c0): its record's px (FUN_0066dde0: FUN_00643310 of (x, y + 1), y +
// 0x28), its tile (FUN_00643340), one row up (0x4dd7f9): the cell itself. FUN_004df1c0 draws a slot's walls, then the
// units standing in it. {x, y}.
constexpr std::array<int, 2> wall_slot(int cell_x, int cell_y) {
    const int record_x = (cell_x - (cell_y + 1)) * 0x50, record_y = ((cell_y + 1 + cell_x) * 0x50 >> 1) + 0x28;
    return { client_tile(2 * record_y + record_x), client_tile(2 * record_y - record_x) - 1 };
}

// Whether a unit at client px (unit_x, unit_y) lands in the view's unit
// grid, the draw list that sets its flag 0x10000000 and so its automap
// icon (FUN_004ddb70 -> FUN_004dd7c0 -> FUN_004dc7b0). `view_x` /
// `view_y`: the view's top left, the player less half the view
// (FUN_0044c990: W / 2, (H - 40) / 2); `width` x `height` the view, W x
// (H - 40) (FUN_00476000). The grid is width / 160 + 11 + height / 80 + 11
// tiles square (FUN_004dce60), from the view's tile less 3 in x and less
// width / 160 + 11 in y (FUN_004ddb70).
constexpr bool in_unit_grid(int view_x, int view_y, int width, int height, int unit_x, int unit_y) {
    const int columns = width / 160 + 11, size = columns + height / 80 + 11;
    const int cell_x = client_tile(2 * unit_y + unit_x) - (client_tile(2 * view_y + view_x) - 3);
    const int cell_y = client_tile(2 * unit_y - unit_x) - (client_tile(2 * view_y - view_x) - columns);
    return cell_x >= 0 && cell_y >= 0 && cell_x < size && cell_y < size;
}

// Whether a room (act tiles) has its units put in that grid: its client
// px box (FUN_00619c40, corners by FUN_006433c0: (x - y) * 80 - 80,
// (x + y) * 40 + 80) meets the view's, widened 200 left and 400 down
// (FUN_004dd7c0).
constexpr bool room_in_view(int view_x, int view_y, int width, int height, int room_x, int room_y, int room_width, int room_height) {
    const int left = (room_x - room_y - room_height) * 80 - 80, top = (room_x + room_y) * 40 + 80;
    const int right = (room_x + room_width - room_y) * 80 - 80, bottom = (room_x + room_width + room_y + room_height) * 40 + 80;
    return left <= view_x + width && top <= view_y + height + 400 && view_x - 200 <= right && view_y <= bottom;
}

}  // namespace d2d::rules
