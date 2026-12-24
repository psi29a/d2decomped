// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for render/tile_blit.hpp.
#include "render/tile_blit.hpp"

#include "common.hpp"

#include <blend.hpp>
#include <dt1.hpp>
#include <light.hpp>
#include <palette.hpp>

#include <algorithm>
#include <array>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <mutex>
#include <thread>
#include <vector>

namespace d2d::client {

namespace {

// Draws a tile's buffer at (screen_x, screen_y), clipped to the framebuffer
// and `rows` once up front: each non-transparent pixel (index 0 is
// see-through) takes colour_at(x, y, index), x and y in the tile's buffer,
// blended at alpha_all (or the hole's alpha there). Opaque draws skip the blend.
// A wall's own alpha under 0xff (a see-through wall's fade: FUN_004df1c0 hands it to driver +0xa0, whose block
// callback FUN_004f84f0 blends T[screen][lit]): under 0x40 nothing is drawn, else the PL2 alpha table it picks,
// 0xc0 up three quarters of the tile (table 0, +0x3500), 0x80 up half (table 1), else a quarter (table 2).
// The roof's hole (d2d's) blends in RGB.
template <class ColourAt>
void blit_tile_pixels(std::vector<std::uint8_t>& framebuffer, const d2d::dt1::Tile& tile,   // 0x4f7ea0
                      int screen_x, int screen_y, int alpha_all, const Hole* hole, Rows rows, ColourAt colour_at) {
    const int screen_w = fb_width(framebuffer);
    const int x_begin = std::max(0, -screen_x), x_end = std::min(tile.width, screen_w - screen_x);
    const int y_begin = std::max(0, rows.begin - screen_y), y_end = std::min(std::abs(tile.height), std::min(fb_height(), rows.end) - screen_y);
    if (x_begin >= x_end) return;
    const bool opaque = !hole && alpha_all >= 255;
    if (!hole && alpha_all < 0x40) return;
    const auto table = alpha_all >= 0xc0 ? d2d::palette::Blend::kAlpha75 : alpha_all >= 0x80 ? d2d::palette::Blend::kAlpha50 : d2d::palette::Blend::kAlpha25;
    for (int y = y_begin; y < y_end; ++y) {
        const int pixel_y = screen_y + y;
        const auto* row = tile.pixels.data() + std::size_t(y) * std::size_t(tile.width);
        auto* line = framebuffer.data() + std::size_t(pixel_y) * std::size_t(screen_w) * 4;   // the row's first pixel; screen_x + x >= 0 inside the clip
        if (opaque) {
            for (int x = x_begin; x < x_end; ++x) {
                const std::uint8_t idx = row[x];
                if (idx == 0) continue;
                const auto colour = colour_at(x, y, idx);
                auto* pixel = line + std::size_t(screen_x + x) * 4;
                pixel[0] = colour.r; pixel[1] = colour.g; pixel[2] = colour.b; pixel[3] = 0xFF;
            }
            continue;
        }
        for (int x = x_begin; x < x_end; ++x) {
            const std::uint8_t idx = row[x];
            if (idx == 0) continue;
            const auto colour = colour_at(x, y, idx);
            auto* pixel = line + std::size_t(screen_x + x) * 4;
            const int alpha = hole ? hole->alpha(screen_x + x, pixel_y, alpha_all) : alpha_all;
            if (alpha >= 255) { pixel[0] = colour.r; pixel[1] = colour.g; pixel[2] = colour.b; }
            else if (!hole) {
                const auto mixed = d2d::palette::blend(table, d2d::palette::Rgba{ pixel[0], pixel[1], pixel[2], 0xFF }, colour);
                pixel[0] = mixed.r; pixel[1] = mixed.g; pixel[2] = mixed.b;
            } else { pixel[0] = std::uint8_t((pixel[0] * (255 - alpha) + colour.r * alpha) / 255); pixel[1] = std::uint8_t((pixel[1] * (255 - alpha) + colour.g * alpha) / 255); pixel[2] = std::uint8_t((pixel[2] * (255 - alpha) + colour.b * alpha) / 255); }
            pixel[3] = 0xFF;
        }
    }
}

}  // namespace

void blit_dt1_tile(std::vector<std::uint8_t>& framebuffer,
                   // 0x4f69b0, 0x4f8810: a flat-lit block, its spans or RLE.
                   const d2d::dt1::Tile& tile,
                   const d2d::palette::Palette& pal,
                   int screen_x, int screen_y, int alpha_all , const Hole* hole, Rows rows) {
    // Opaque through one palette (most floors): each index is a whole 32-bit
    // pixel, alpha 0xFF as blit_tile_pixels writes it, so one store a pixel.
    if (!hole && alpha_all >= 255) {
        const int screen_w = fb_width(framebuffer);
        const int x_begin = std::max(0, -screen_x), x_end = std::min(tile.width, screen_w - screen_x);
        const int y_begin = std::max(0, rows.begin - screen_y), y_end = std::min(std::abs(tile.height), std::min(fb_height(), rows.end) - screen_y);
        if (x_begin >= x_end) return;
        std::array<std::uint32_t, 256> lut{};
        for (std::size_t i = 0; i < 256; ++i) {
            const auto colour = pal[std::uint8_t(i)];
            std::memcpy(&lut[i], &colour, 4);
            lut[i] |= 0xFF000000u;
        }
        for (int y = y_begin; y < y_end; ++y) {
            const auto* row = tile.pixels.data() + std::size_t(y) * std::size_t(tile.width);
            auto* line = framebuffer.data() + (std::size_t(screen_y + y) * std::size_t(screen_w) + std::size_t(screen_x)) * 4;
            for (int x = x_begin; x < x_end; ++x) {
                const std::uint8_t idx = row[x];
                if (idx) std::memcpy(line + std::size_t(x) * 4, &lut[idx], 4);
            }
        }
        return;
    }
    blit_tile_pixels(framebuffer, tile, screen_x, screen_y, alpha_all, hole, rows, [&](int, int, std::uint8_t idx) { return pal[idx]; });
}

void blit_dt1_shadow(std::vector<std::uint8_t>& framebuffer, const d2d::dt1::Tile& tile,
                     const d2d::palette::Palette& pal, int screen_x, int screen_y) {
    const int screen_w = fb_width(framebuffer);
    const int x_begin = std::max(0, -screen_x), x_end = std::min(tile.width, screen_w - screen_x);
    const int y_begin = std::max(0, -screen_y), y_end = std::min(std::abs(tile.height), fb_height() - screen_y);
    if (x_begin >= x_end) return;
    for (int y = y_begin; y < y_end; ++y) {
        const auto* row = tile.pixels.data() + std::size_t(y) * std::size_t(tile.width);
        auto* line = framebuffer.data() + std::size_t(screen_y + y) * std::size_t(screen_w) * 4;
        for (int x = x_begin; x < x_end; ++x) {
            const std::uint8_t idx = row[x];
            if (idx == 0) continue;
            const auto colour = pal[idx];
            auto* pixel = line + std::size_t(screen_x + x) * 4;
            const auto mixed = d2d::palette::blend(d2d::palette::Blend::kAlpha75, { pixel[0], pixel[1], pixel[2], 0xFF }, colour);
            pixel[0] = mixed.r; pixel[1] = mixed.g; pixel[2] = mixed.b;
        }
    }
}

void blit_dt1_tile_lit(std::vector<std::uint8_t>& framebuffer, const d2d::dt1::Tile& tile, const Lighting& light,
                       int screen_x, int screen_y, int cell_x, int cell_y, int alpha_all , const Hole* hole, Rows rows) {
    // A floor whose DT1 material has 0x100 is drawn at full light
    // (FUN_004de410: its table all 0xff; lava).
    if (tile.material_flags & 0x100) { blit_dt1_tile(framebuffer, tile, (*light.pal)[31], screen_x, screen_y, alpha_all, hole, rows); return; }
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
    if (low >> 3 == high >> 3) { blit_dt1_tile(framebuffer, tile, pals[std::size_t(low >> 3)], screen_x, screen_y, alpha_all, hole, rows); return; }
    // Each 32 x 16 block (subtile (bx, by)) as the software driver's block
    // callback FUN_004f8b80 takes it: flat at A >> 3 when its four entries
    // barely differ, else four corner levels, each the mean of four entries
    // (the right one with game.exe's odd pick: C, not D), top-left,
    // top-right, bottom-right, bottom-left of the block; each row runs down
    // the left and right edges (FUN_004f8850), then across through the ramp
    // table 0x7ca320 (floor(L + (R - L) * u / 32)), each pixel palette[ramp][index] (an iso block
    // FUN_004f6bb0, an RLE one FUN_004f71a0; at the view's edge FUN_004f89f0, a flat block there
    // FUN_004f88b0); A..D are entries 9, 10, 17, 18.
    struct Block { bool flat; int level, v0, v1, v2, v3; };
    std::array<Block, 25> blocks{};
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
    auto level = [&](int offset_x, int offset_y) {
        // The subtile under the pixel (its diamond's block), then where in
        // the block's rectangle it lies. Tall floors' and roofs' pixels past
        // the 5 x 5 take the nearest block. floor((x / 16 + y / 8) / 2) is
        // (x + 2y) >> 5 exactly; a ramp's floor(step / 32) is step >> 5.
        const int block_x = std::clamp((offset_x + 2 * offset_y) >> 5, 0, 4);
        const int block_y = std::clamp((2 * offset_y - offset_x) >> 5, 0, 4);
        const auto& block = blocks[std::size_t(block_y * 5 + block_x)];
        if (block.flat) return std::size_t(block.level);
        const int along = std::clamp(offset_x - ((block_x - block_y) * 16 - 16), 0, 31), row_in = std::clamp(offset_y - (block_x + block_y) * 8, 0, 15);
        const int left = (block.v0 * 16 + (block.v3 - block.v0) * row_in) >> 7, right = (block.v1 * 16 + (block.v2 - block.v1) * row_in) >> 7;
        return std::size_t(std::clamp(left + (((right - left) * along) >> 5), 0, 31));   // 0x4f7cc0
    };
    blit_tile_pixels(framebuffer, tile, screen_x, screen_y, alpha_all, hole, rows, [&](int x, int y, std::uint8_t idx) {
        return pals[level(x - kIsoW / 2, y - tile.y_shift)][idx];   // from the diamond's top: block (0, 0) at x 64, y 0
    });
}

void blit_dt1_wall_lit(std::vector<std::uint8_t>& framebuffer, const d2d::dt1::Tile& tile, const Lighting& light,   // 0x5131b0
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
    std::array<int, 6> lights{};
    int low = 255, high = 0;
    for (std::size_t k = 0; k < lights.size(); ++k) {
        lights[k] = light.grid.at(cell_x * 5 + points[k][0], cell_y * 5 + points[k][1]);
        low = std::min(low, lights[k]); high = std::max(high, lights[k]);
    }
    const auto& pals = *light.pal;
    if (low >> 3 == high >> 3) { blit_dt1_tile(framebuffer, tile, pals[std::size_t(low >> 3)], screen_x, screen_y, alpha_all, hole); return; }
    // A block (FUN_004f8120): flat at the left light's level when its two
    // lights differ by under 10 (FUN_004f8050: map[src], FUN_004f6f60, at the view's edge FUN_004f7580), else
    // the ramp between their levels (its columns FUN_004f71a0, at the view's edge FUN_004f7850).
    blit_tile_pixels(framebuffer, tile, screen_x, screen_y, alpha_all, hole, {}, [&](int x, int, std::uint8_t idx) {
        const int column = std::min(x / 32, 4), along = x - column * 32;
        const int left = lights[std::size_t(column)], right = lights[std::size_t(column) + 1];
        const int lvl = std::abs(right - left) < 10 ? left >> 3 : (left >> 3) + ((((right >> 3) - (left >> 3)) * along) >> 5);
        return pals[std::size_t(lvl)][idx];
    });
}

void draw_in_bands(int bands, const std::function<void(Rows)>& draw) {
    const int band_height = (fb_height() + bands - 1) / bands;
    const std::function<void(int)> band = [&](int index) { draw({ index * band_height, (index + 1) * band_height }); };
    if (bands <= 1) { band(0); return; }
    // Made on the first call and never destroyed: at exit a static pool's
    // destructor would run while its workers still wait on it, and hang.
    struct Pool {
        std::mutex mutex;
        std::condition_variable wake, done;
        const std::function<void(int)>* job = nullptr;
        int jobs = 0;          // this round's bands, the caller's (0) included
        int pending = 0;       // the workers' bands not drawn yet
        std::uint64_t round = 0;
        int workers = 0;
    };
    static Pool& pool = *new Pool;
    std::unique_lock lock(pool.mutex);
    for (; pool.workers < bands - 1; ++pool.workers)
        std::thread([index = pool.workers + 1] {
            std::uint64_t seen = 0;
            std::unique_lock worker_lock(pool.mutex);
            for (;;) {
                pool.wake.wait(worker_lock, [&] { return pool.round != seen; });
                seen = pool.round;
                if (index >= pool.jobs) continue;
                const auto* work = pool.job;
                worker_lock.unlock();
                (*work)(index);
                worker_lock.lock();
                if (--pool.pending == 0) pool.done.notify_one();
            }
        }).detach();
    pool.job = &band;
    pool.jobs = bands;
    pool.pending = bands - 1;
    ++pool.round;
    lock.unlock();
    pool.wake.notify_all();
    band(0);
    lock.lock();
    pool.done.wait(lock, [&] { return pool.pending == 0; });
    pool.job = nullptr;
}

}  // namespace d2d::client
