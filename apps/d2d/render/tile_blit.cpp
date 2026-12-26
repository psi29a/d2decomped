// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for render/tile_blit.hpp.
#include "render/tile_blit.hpp"

#include "render/draw_list.hpp"

#include <dt1.hpp>
#include <light.hpp>
#include <palette.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <optional>
#include <span>
#include <vector>

namespace d2d::client {

namespace {

// A wall's own alpha under 0xff (a see-through wall's fade: FUN_004df1c0 hands it to driver +0xa0, whose block
// callback FUN_004f84f0 blends T[screen][lit]): under 0x40 nothing is drawn, else the PL2 alpha table it picks,
// 0xc0 up three quarters of the tile (table 0, +0x3500), 0x80 up half (table 1), else a quarter (table 2).
// The roof's hole (d2d's) blends in RGB.
std::optional<Draw> tile_draw(const d2d::dt1::Tile& tile, int screen_x, int screen_y, int alpha_all, const Hole* hole) {
    if (!hole && alpha_all < 0x40) return std::nullopt;
    Draw draw{ .pixels = tile.pixels.data(), .picture = tile.picture.number, .width = tile.width, .height = std::abs(tile.height), .left = screen_x, .top = screen_y };
    if (hole) { draw.mix = Mix::hole; draw.hole = hole; draw.alpha = alpha_all; }
    else if (alpha_all < 0xff) {
        draw.mix = Mix::table;
        draw.blend = alpha_all >= 0xc0 ? d2d::palette::Blend::kAlpha75 : alpha_all >= 0x80 ? d2d::palette::Blend::kAlpha50 : d2d::palette::Blend::kAlpha25;
    }
    return draw;
}

void paint_all(std::vector<std::uint8_t>& framebuffer, const DrawList& list, Rows rows) {
    for (const auto& draw : list.draws) paint(framebuffer, draw, rows);
}

// The first `count` corners' colours over the unlit tile; all alike, flat.
void list_tinted(DrawList& list, const d2d::dt1::Tile& tile, const Lighting& light, Tint tint, std::size_t count, int screen_x, int screen_y, int alpha_all, const Hole* hole) {
    if (std::ranges::all_of(std::span(tint.corners).first(count), [&](const auto& corner) { return corner == tint.corners[0]; })) tint.over = Tint::Over::flat;
    list_tile(list, tile, (*light.pal)[31], screen_x, screen_y, alpha_all, hole, &list.tints.emplace_back(tint));
}

}  // namespace

void list_tile(DrawList& list, const d2d::dt1::Tile& tile, const d2d::palette::Palette& pal, int screen_x, int screen_y, int alpha_all, const Hole* hole, const Tint* tint) {
    if (auto draw = tile_draw(tile, screen_x, screen_y, alpha_all, hole)) {
        draw->palettes = &pal;
        draw->tint = tint;
        list.draws.push_back(*draw);
    }
}

void list_shadow(DrawList& list, const d2d::dt1::Tile& tile, const d2d::palette::Palette& pal, int screen_x, int screen_y, const Tint* tint) {
    list.draws.push_back({ .pixels = tile.pixels.data(), .picture = tile.picture.number, .width = tile.width, .height = std::abs(tile.height), .left = screen_x, .top = screen_y,
                           .palettes = &pal, .tint = tint, .mix = Mix::table, .blend = d2d::palette::Blend::kAlpha75 });
}

void blit_dt1_tile(std::vector<std::uint8_t>& framebuffer, const d2d::dt1::Tile& tile, const d2d::palette::Palette& pal,
                   int screen_x, int screen_y, int alpha_all, const Hole* hole, Rows rows) {
    DrawList list;
    list_tile(list, tile, pal, screen_x, screen_y, alpha_all, hole);
    paint_all(framebuffer, list, rows);
}

void blit_dt1_shadow(std::vector<std::uint8_t>& framebuffer, const d2d::dt1::Tile& tile, const d2d::palette::Palette& pal, int screen_x, int screen_y) {
    DrawList list;
    list_shadow(list, tile, pal, screen_x, screen_y);
    paint_all(framebuffer, list, {});
}

void blit_dt1_tile_lit(std::vector<std::uint8_t>& framebuffer, const d2d::dt1::Tile& tile, const Lighting& light,
                       int screen_x, int screen_y, int cell_x, int cell_y, int alpha_all, const Hole* hole, Rows rows) {
    DrawList list;
    list_tile_lit(list, tile, light, screen_x, screen_y, cell_x, cell_y, alpha_all, hole);
    paint_all(framebuffer, list, rows);
}

void blit_dt1_wall_lit(std::vector<std::uint8_t>& framebuffer, const d2d::dt1::Tile& tile, const Lighting& light,
                       int screen_x, int screen_y, int cell_x, int cell_y, bool in_front, int alpha_all, const Hole* hole) {
    DrawList list;
    list_wall_lit(list, tile, light, screen_x, screen_y, cell_x, cell_y, in_front, alpha_all, hole);
    paint_all(framebuffer, list, {});
}

void list_tile_lit(DrawList& list, const d2d::dt1::Tile& tile, const Lighting& light,
                   int screen_x, int screen_y, int cell_x, int cell_y, int alpha_all, const Hole* hole) {
    // A floor whose DT1 material has 0x100 is drawn at full light
    // (FUN_004de410: its table all 0xff; lava).
    if (tile.material_flags & 0x100) { list_tile(list, tile, (*light.pal)[31], screen_x, screen_y, alpha_all, hole); return; }
    if (light.coloured()) {                                 // FUN_004de070: the grid at the tile's 6 x 6 subtile corners
        Tint tint{ .over = Tint::Over::floor, .y_shift = tile.y_shift };
        for (int corner = 0; corner < 36; ++corner) tint.corners[std::size_t(corner)] = light.grid.lit(cell_x * 5 + corner % 6, cell_y * 5 + corner / 6);
        list_tinted(list, tile, light, tint, 36, screen_x, screen_y, alpha_all, hole);
        return;
    }
    // FUN_004ddef0: an 8 x 8 table of the grid round the tile, entry (col,
    // row) the subtile (x - 1 + col, y - 1 + row) from the cell's.
    std::array<int, 64> table{};
    int low = 255, high = 0;
    for (int row = 0; row < 8; ++row)
        for (int col = 0; col < 8; ++col) {
            const int value = light.grid.at(cell_x * 5 - 1 + col, cell_y * 5 - 1 + row);
            table[std::size_t(row * 8 + col)] = value;
            low = std::min(low, value); high = std::max(high, value);
        }
    const auto& pals = *light.pal;
    if (low >> 3 == high >> 3) { list_tile(list, tile, pals[std::size_t(low >> 3)], screen_x, screen_y, alpha_all, hole); return; }
    // Each 32 x 16 block (subtile (bx, by)) as the software driver's block
    // callback FUN_004f8b80 takes it: flat at A >> 3 when its four entries
    // barely differ, else four corner levels, each the mean of four entries
    // (the right one with game.exe's odd pick: C, not D), top-left,
    // top-right, bottom-right, bottom-left of the block; each row runs down
    // the left and right edges (FUN_004f8850), then across through the ramp
    // table 0x7ca320 (floor(L + (R - L) * u / 32)), each pixel palette[ramp][index] (an iso block
    // FUN_004f6bb0, an RLE one FUN_004f71a0; at the view's edge FUN_004f89f0, a flat block there
    // FUN_004f88b0); A..D are entries 9, 10, 17, 18.
    auto draw = tile_draw(tile, screen_x, screen_y, alpha_all, hole);
    if (!draw) return;
    auto& [blocks, y_shift] = list.floor_lights.emplace_back();
    y_shift = tile.y_shift;
    auto entry = [&](int row, int col) { return table[std::size_t(row * 8 + col)]; };
    for (int block_y = 0; block_y < 5; ++block_y)
        for (int block_x = 0; block_x < 5; ++block_x) {
            const int ent_a = entry(block_y + 1, block_x + 1), ent_b = entry(block_y + 1, block_x + 2), ent_c = entry(block_y + 2, block_x + 1), ent_d = entry(block_y + 2, block_x + 2);
            auto& block = blocks[std::size_t(block_y * 5 + block_x)];
            block.flat = std::abs(ent_b - ent_a) + std::abs(ent_c - ent_a) + std::abs(ent_d - ent_b) < 10;
            block.level = ent_a >> 3;
            block.v0 = (ent_c + entry(block_y + 2, block_x) + ent_a + entry(block_y + 1, block_x)) >> 2;
            block.v1 = (entry(block_y, block_x + 1) + entry(block_y, block_x + 2) + ent_b + ent_a) >> 2;
            block.v2 = (entry(block_y + 2, block_x + 3) + ent_c + entry(block_y + 1, block_x + 3) + ent_b) >> 2;
            block.v3 = (entry(block_y + 3, block_x + 1) + entry(block_y + 3, block_x + 2) + ent_d + ent_c) >> 2;
        }
    draw->palettes = pals.data();
    draw->floor_light = &list.floor_lights.back();
    list.draws.push_back(*draw);
}

void list_wall_lit(DrawList& list, const d2d::dt1::Tile& tile, const Lighting& light,   // 0x5131b0
                   int screen_x, int screen_y, int cell_x, int cell_y, bool in_front, int alpha_all, const Hole* hole) {
    // 0x72a9e8 (0x72abc8 for a wall in front) by the tile's direction, filled
    // at start-up (read live): subtiles from the cell's top corner, one per
    // 32-pixel column edge.
    using Points = std::array<std::array<int, 2>, 6>;
    static constexpr std::array<Points, 5> kPoints{ {
        { { { 0, 0 }, { 0, 0 }, { 0, 0 }, { 0, 0 }, { 0, 0 }, { 0, 0 } } },
        { { { 2, 5 }, { 2, 3 }, { 2, 1 }, { 2, -1 }, { 2, -3 }, { 2, -5 } } },
        { { { -5, 2 }, { -3, 2 }, { -1, 2 }, { 1, 2 }, { 3, 2 }, { 5, 2 } } },
        { { { 2, 5 }, { 2, 3 }, { 2, 2 }, { 2, 2 }, { 3, 2 }, { 5, 2 } } },
        { { { -5, 2 }, { -3, 2 }, { -1, 2 }, { 2, -1 }, { 2, -3 }, { 2, -5 } } },
    } };
    static constexpr std::array<Points, 5> kFrontPoints{ {
        { { { 0, 0 }, { 0, 0 }, { 0, 0 }, { 0, 0 }, { 0, 0 }, { 0, 0 } } },
        { { { -2, 5 }, { -2, 3 }, { -2, 1 }, { -2, -1 }, { -2, -3 }, { -2, -5 } } },
        { { { -5, -2 }, { -3, -2 }, { -1, -2 }, { 1, -2 }, { 3, -2 }, { 5, -2 } } },
        { { { -2, 5 }, { -2, 3 }, { -2, -2 }, { -2, -2 }, { 3, -2 }, { 5, -2 } } },
        { { { -5, -2 }, { -3, -2 }, { -1, -2 }, { -2, -1 }, { -2, -3 }, { -2, -5 } } },
    } };
    const auto& points = (in_front ? kFrontPoints : kPoints)[std::size_t(tile.direction >= 1 && tile.direction <= 4 ? tile.direction : 0)];
    if (light.coloured()) {                                 // FUN_0050cdd0
        Tint tint{ .over = Tint::Over::wall };
        for (std::size_t edge = 0; edge < points.size(); ++edge) tint.corners[edge] = light.grid.lit(cell_x * 5 + points[edge][0], cell_y * 5 + points[edge][1]);
        list_tinted(list, tile, light, tint, points.size(), screen_x, screen_y, alpha_all, hole);
        return;
    }
    std::array<int, 6> lights{};
    int low = 255, high = 0;
    for (std::size_t k = 0; k < lights.size(); ++k) {
        lights[k] = light.grid.at(cell_x * 5 + points[k][0], cell_y * 5 + points[k][1]);
        low = std::min(low, lights[k]); high = std::max(high, lights[k]);
    }
    const auto& pals = *light.pal;
    if (low >> 3 == high >> 3) { list_tile(list, tile, pals[std::size_t(low >> 3)], screen_x, screen_y, alpha_all, hole); return; }
    if (auto draw = tile_draw(tile, screen_x, screen_y, alpha_all, hole)) {
        draw->palettes = pals.data();
        draw->wall_light = &list.wall_lights.emplace_back(WallLight{ lights });
        list.draws.push_back(*draw);
    }
}

}  // namespace d2d::client
