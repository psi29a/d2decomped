// SPDX-License-Identifier: GPL-3.0-or-later
// The world's picture as data: what to draw, back to front, before any pixel is written, so that
// more than one renderer can draw it (docs/design/rendering.md "The draw list").
#pragma once

#include <palette.hpp>

#include <array>
#include <climits>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <functional>
#include <utility>
#include <vector>

namespace d2d::client {

// The screen rows [begin, end) a draw may write: all of them, or one band when several threads
// draw (draw_in_bands).
struct Rows {
    int begin = 0;
    int end = INT_MAX;
};

// A see-through hole in what's drawn (the roof cut-out round each player).
struct Hole {
    std::vector<std::pair<int, int>> centres;       // screen centres (a player each: local co-op's several), pixels
    int radius = 0;
    // The alpha a pixel at (px, py) keeps: 0x40 in a hole's inner half,
    // rising to 0xff at its rim.
    [[nodiscard]] int alpha(int pixel_x, int pixel_y, int base_alpha) const;
};

// A floor's light: a level, or four corner levels, for each 32 x 16 block of its 5 x 5.
struct FloorLight {
    struct Block { bool flat; int level, v0, v1, v2, v3; };
    std::array<Block, 25> blocks{};
    int y_shift = 0;                                 // the tile's: its diamond's top row in the cel
};

// A wall's: a light at each edge of its 32-pixel columns.
struct WallLight {
    std::array<int, 6> lights{};
};

enum class Mix : std::uint8_t {
    opaque,
    table,      // through the PL2 table `Draw::blend`
    hole,       // RGB, by the hole's alpha at the pixel
    add,        // RGB, the sum
};

// One picture on the screen: `width` x `height` palette indices, row by row, 0 see-through.
struct Draw {
    const std::uint8_t* pixels = nullptr;
    int width = 0, height = 0;
    int left = 0, top = 0;                           // where its first pixel goes
    int bottom = INT_MAX;                            // no row at or past this one
    // Its colours: `palettes[0]`, or with a light the palette of each pixel's level of the 32 there.
    const d2d::palette::Palette* palettes = nullptr;
    const FloorLight* floor_light = nullptr;
    const WallLight* wall_light = nullptr;
    const Hole* hole = nullptr;
    int alpha = 0xFF;                                // Mix::hole's, away from the hole
    Mix mix = Mix::opaque;
    d2d::palette::Blend blend = d2d::palette::Blend::kAlpha50;
    // A unit's shadow: every other row, up from the bottom one, each a row up and a pixel left of the
    // last, all in palette index 0. (left, top) is where the bottom row starts.
    bool slanted = false;
};

struct DrawList {
    std::vector<Draw> draws;
    // What the draws point to that nothing else keeps; a deque's elements stay where they are.
    std::deque<d2d::palette::Palette> palettes;
    std::deque<FloorLight> floor_lights;
    std::deque<WallLight> wall_lights;
    std::deque<Hole> holes;
    std::deque<std::vector<std::uint8_t>> pictures;
};

// Whether any pixel of `draw` lands on a screen `screen_w` wide (not for a slanted one).
[[nodiscard]] bool reaches_screen(const Draw& draw, int screen_w);

void paint(std::vector<std::uint8_t>& framebuffer, const Draw& draw, Rows rows = {});
// The whole list in order, a long one on several threads.
void paint(std::vector<std::uint8_t>& framebuffer, const DrawList& list);

// Runs draw(band, rows) once for each of `bands` horizontal bands of the screen,
// at the same time: the first on the calling thread, the others on worker
// threads, and returns when all are done. The workers start on the first
// call and live as long as the process. Called from one thread at a time.
void draw_in_bands(int bands, const std::function<void(int band, Rows)>& draw);

}  // namespace d2d::client
