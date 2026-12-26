// SPDX-License-Identifier: GPL-3.0-or-later
// The world's picture as data: what to draw, back to front, before any pixel is written, so that
// more than one renderer can draw it (docs/design/rendering.md "The draw list").
#pragma once

#include <light_colour.hpp>
#include <palette.hpp>

#include <array>
#include <climits>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <functional>
#include <memory>
#include <optional>
#include <unordered_map>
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
    [[nodiscard]] int alpha_at(int distance_sq) const;   // from one centre, inside the radius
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

// Coloured light: what a picture's colours are multiplied by, x / 255 a channel.
struct Tint {
    enum class Over : std::uint8_t {
        flat,       // corners[0] all over
        floor,      // the 6 x 6 corners of a floor's 5 x 5 blocks, row by row
        wall,       // six, at the edges of its 32-pixel columns
    };
    Over over = Over::flat;
    int y_shift = 0;                                 // FloorLight's
    std::array<d2d::rules::LightColour, 36> corners{};
};

// A picture leaned back (perspective.hpp): it's placed on the screen as flat as any, and shown where this puts that.
struct Warp {
    struct Plane {
        int left = INT_MIN, right = INT_MAX;         // the flat columns that lie in it
        std::array<float, 9> to_flat{}, from_flat{}; // 3 x 3 row by row, the third row what the others are divided by
    };
    std::array<Plane, 3> planes{};
    int count = 1;
    struct Spot { int x, y, within_x, within_y; };   // a flat pixel, and where in it, in 16ths
    // The spot seen at a screen pixel.
    [[nodiscard]] std::optional<Spot> spot_at(int pixel_x, int pixel_y) const;
    [[nodiscard]] std::optional<std::array<int, 2>> flat_at(int pixel_x, int pixel_y) const;
};

enum class Mix : std::uint8_t {
    opaque,
    table,      // through the PL2 table `Draw::blend`
    hole,       // RGB, by the hole's alpha at the pixel
    share,      // RGB, by `Draw::share`
};

// How a mix takes each channel, at most 255.
struct Share {
    enum class How : std::uint8_t {
        sum,        // (what's under x keep + the colour x colour) / parts
        times,      // what's under x the colour / parts
        cover,      // the colour over what's under, by the colour's own alpha
        lighter,    // the lighter of the two
    };
    std::uint8_t keep = 1, colour = 1, parts = 1;
    How how = How::sum;
    constexpr bool operator==(const Share&) const = default;
};
inline constexpr Share kOver{ 0, 1, 1 }, kHalf{ 1, 1, 2 }, kQuarter{ 3, 1, 4 },
    kCover{ .how = Share::How::cover }, kLighter{ .how = Share::How::lighter };

// One picture on the screen: `width` x `height` palette indices, row by row, 0 see-through; with no
// `pixels`, that rectangle in `colour`.
struct Draw {
    const std::uint8_t* pixels = nullptr;
    std::uint64_t picture = 0;                       // the pixels' number (picture::Id), 0: this frame's alone (DrawList::loose)
    int width = 0, height = 0;
    int left = 0, top = 0;                           // where its first pixel goes
    int bottom = INT_MAX;                            // no row at or past this one
    int clip_left = 0, clip_top = 0, clip_right = INT_MAX;   // nor outside these (not for a lit or a slanted one)
    // Its colours: `palettes[0]`, or with a light the palette of each pixel's level of the 32 there.
    const d2d::palette::Palette* palettes = nullptr;
    const FloorLight* floor_light = nullptr;
    const WallLight* wall_light = nullptr;
    const Tint* tint = nullptr;                      // in place of a light; a floor or wall one, unclipped too
    const Warp* warp = nullptr;                      // its clips are then the flat picture's
    const Hole* hole = nullptr;
    int alpha = 0xFF;                                // Mix::hole's, away from the hole
    Mix mix = Mix::opaque;
    d2d::palette::Blend blend = d2d::palette::Blend::kAlpha50;
    Share share{};
    d2d::palette::Rgba colour{};
    // A unit's shadow: every other row, up from the bottom one, each a row up and a pixel left of the
    // last, all in palette index 0. (left, top) is where the bottom row starts.
    bool slanted = false;
    bool smooth = false;                             // a blend of the four pixels round each spot (a floor: Mix::opaque, unclipped, no wall_light)
};

struct DrawList {
    std::vector<Draw> draws;
    // What the draws point to that nothing else keeps; a deque's elements stay where they are.
    std::deque<d2d::palette::Palette> palettes;
    std::deque<FloorLight> floor_lights;
    std::deque<WallLight> wall_lights;
    std::deque<Tint> tints;
    std::deque<Warp> warps;
    std::deque<Hole> holes;
    std::deque<std::vector<std::uint8_t>> loose;     // pictures of this frame alone
    std::vector<std::shared_ptr<const void>> held;   // what else must last as long
    const Warp* leaning = nullptr;                   // how list_frame's next draws lean

    // `pal` as it is now, for as long as the list: its own copy, made once.
    [[nodiscard]] const d2d::palette::Palette& keep(const d2d::palette::Palette& pal);
    // `pal` with each colour times the tint / 255.
    [[nodiscard]] const d2d::palette::Palette& tinted(const d2d::palette::Palette& pal, d2d::palette::Rgba tint);
    void clear();

private:
    struct Tinted { const d2d::palette::Palette* base; d2d::palette::Rgba tint; const d2d::palette::Palette* made; };
    std::unordered_map<const d2d::palette::Palette*, const d2d::palette::Palette*> kept_;   // where it was: the copy
    std::vector<Tinted> tinted_;
};

// `pal` with each colour times the tint / 255, the alphas as they are.
[[nodiscard]] d2d::palette::Palette scaled(const d2d::palette::Palette& pal, d2d::palette::Rgba tint);

// The draws from `first` on blend in RGB as the 3D drivers do, not through the PL2's tables.
void blend_in_rgb(DrawList& list, std::size_t first);

// The screen it covers, unclipped; for a warped one at least that.
struct Box { int left = 0, top = 0, right = 0, bottom = 0; };
[[nodiscard]] Box box_of(const Draw& draw);
// The screen rows it covers, unclipped.
[[nodiscard]] Rows rows_of(const Draw& draw);
// Whether any pixel of `draw` lands on a screen `screen_w` wide (not for a slanted one); of a warped one, any of its box.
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
