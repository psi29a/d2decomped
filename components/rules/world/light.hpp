// SPDX-License-Identifier: GPL-3.0-or-later
// Time of day and light — game.exe 1.14d. The day is ENVIRONMENT\Env.cpp,
// the light grid the client's (0x4744b0..0x475b20).
// docs/research/re/lighting.md.
#pragma once

#include "level_ids.hpp"
#include "light_colour.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <span>
#include <vector>

namespace d2d::rules {

// The day's six phases (0x7443f0): the degree each starts at and its type
// (0 day, 1 dusk, 2 night, 3 dawn). 128 frames a degree (0x7443e4).
struct DayPhase { int start, type; };
inline constexpr std::array<DayPhase, 6> kDay{ { { 320, 3 }, { 340, 3 }, { 0, 0 }, { 160, 1 }, { 180, 1 }, { 200, 2 } } };
inline constexpr int kDayScale = 128;
// The eclipse's phases (0x744480: Tainted Sun's dark sky), and the starts
// Act 4's eclipse steps past instead (0x744438).
inline constexpr std::array<DayPhase, 6> kEclipse{ { { 300, 3 }, { 0, 0 }, { 60, 1 }, { 120, 2 }, { 180, 2 }, { 240, 2 } } };
inline constexpr std::array<DayPhase, 6> kAct4Eclipse{ { { 340, 3 }, { 350, 3 }, { 0, 0 }, { 180, 1 }, { 190, 1 }, { 200, 2 } } };

// Act 4's light has no sun (FUN_0061bb80 with act 3): each level's target
// from the table at 0x61bcc8, any other level act + 13 = 16.
constexpr int act4_light(int level_id) {
    using namespace level_ids;
    switch (level_id) {
    case kPandemoniumFortress: return 0x80;
    case kOuterSteppes: return 0x40;
    case kPlainsOfDespair: return 0x38;
    case kCityOfTheDamned: return 0x30;
    default: return 16;
    }
}
// ... which the light moves toward one a frame (FUN_0061bb80).
constexpr int light_toward(int light, int target) { return light < target ? light + 1 : light > target ? light - 1 : light; }

// A game's clock; a new game starts at sunrise (FUN_0061be40).
// The eclipse (+0x30) as the client has it from S->C 0x53 (FUN_0061c240):
// its own phases, no night's extra frame, and the light falling 8 a frame
// to 32 (FUN_0061bb80), whatever the hour.
// The software renderer draws intensity only; the colours are coloured light's.
struct Day {
    int phase = 2, time = 0;                   // time: frames into the day
    bool eclipse = false;
    int dimmed = 255;                          // the eclipse's intensity (+0xc), falling
    // The environment's intensity (+0xc, FUN_0061c0e0), what raised roofs
    // take: intensity() but in Act 4, where it fades to act4_light from
    // what the last act left. A new game's is sunrise's 128 (FUN_0061be40).
    int environment = 128;
    // A client frame (FUN_0061bee0, `act` 0-based): one frame; out of the
    // eclipse 16 in Act 4, else two at night (ten in Act 3). Past the next
    // phase's start the phase moves on and the clock snaps to that start
    // (the eclipse's in Act 4 are 0x744438's, but it snaps to 0x744480's).
    // game.exe bug (bugs.md #9): phase 2 starts at 0°, so phase 1 moves on
    // at its first frame and the day is 340° long. Then the environment's
    // intensity in `level_id` (FUN_0061bb80).
    void step(int act = 0, int level_id = 0) {
        ++time;
        if (!eclipse) time += act == 3 ? 15 : kDay[std::size_t(phase)].type != 2 ? 0 : act == 2 ? 9 : 1;
        if (time >= 360 * kDayScale) time = 0;
        const auto& starts = !eclipse ? kDay : act == 3 ? kAct4Eclipse : kEclipse;
        const int next = (phase + 1) % 6;
        // 0x61bdf0
        if (starts[std::size_t(next)].start * kDayScale < time) { phase = next; time = (eclipse ? kEclipse : kDay)[std::size_t(next)].start * kDayScale; }
        if (eclipse) dim();
        environment = act == 3 ? light_toward(environment, act4_light(level_id)) : intensity();
    }
    void set(int new_phase, int new_time, bool dark);
    // The environment's colour (+0x18..+0x1a) in `act` (0-based).
    [[nodiscard]] LightColour colour(int act, int level_id) const;
    [[nodiscard]] int intensity() const { return eclipse ? dimmed : sun(); }
    // FUN_0061bb80: sin(angle) · 128 + 128, the sine halved past 180°;
    // 0..255. Sunrise 128, noon 255, midnight 64.
    [[nodiscard]] int sun() const {
        auto sine = float(std::sin(double(time) / kDayScale / 180.0 * 3.1415927410125732));
        if (time >= 180 * kDayScale) sine = float(sine * 0.5);
        return std::clamp(int(double(sine) * 128.0 + 128.0 + 0.5), 0, 255);
    }

private:
    void dim() {
        if (dimmed > 32) dimmed -= 8;
        if (dimmed < 32) dimmed = 32;
    }
};

// Diablo's release (lighting.md "What fills it"): S->C 0x89 event 12
// (FUN_005b5230 as the sanctuary's cleared; the client's 0x46b290 sets
// 0x7a7460 in any level) fills River of Flame and the Chaos Sanctuary at
// 160, (255, 64, 48), ahead of their own light (FUN_0046bdd0, asked first
// by FUN_00474550). Event 13 (classic only, at Diablo's death) ends it at
// once; in LoD it holds until the next game. -1: the level's own light.
inline constexpr int kReleaseLight = 0xa0;
constexpr int release_light(int level_id, bool released) {
    return released && (level_id == level_ids::kRiverOfFlame || level_id == level_ids::kChaosSanctuary) ? kReleaseLight : -1;
}

// The light a near room of another level paints (FUN_00474610, after
// FUN_0046bdd0). Release wins. A dip (`dip_light` >= 0) covers every level
// but the Den, River of Flame and the Chaos Sanctuary. Otherwise the
// level's Intensity, or the day's when it has none (`level_light` < 0).
constexpr int border_room_light(int level_id, int level_light, int day_light, int dip_light, bool diablo_red) {
    if (const int released = release_light(level_id, diablo_red); released >= 0) return released;
    if (dip_light >= 0 && level_id != level_ids::kDenOfEvil && level_id != level_ids::kRiverOfFlame && level_id != level_ids::kChaosSanctuary)
        return dip_light;
    if (level_light >= 0) return level_light;
    return day_light;
}

// The client's frame rate (FUN_0044cce0, each game loop): once over 3000 ms have passed since the last window,
// the frames drawn in it over 3 (0x7a04a8, read by FUN_0044dae0) and the debug overlay's count over 3 (0x7a04b0,
// FUN_0044daf0), both counts cleared. A game starts at 25.
struct FrameRate {
    int fps = 25, frames = 0;              // 0x7a04a8, 0x7a04ac
    int debug_rate = 0, debug_frames = 0;  // 0x7a04b0, 0x7a04b4
    std::uint32_t since_ms = 0;            // 0x7a04b8
    void tick(std::uint32_t now_ms);
};

// Light Quality (FUN_00475780, each frame from FUN_00475800). `option`: the
// Video Options row, 0 Low (0x72da50 set, 0x72a348 clear: always 0), 1 Medium
// and 2 High (0x72da50 clear: both start at 2; LAB_0047cfcf / cfc1 / cfb1).
// Then the frame rate, the frames drawn over the last 3 s over 3 (0x7a04a8,
// FUN_0044cce0 from the game loop FUN_0044efa0, 25 as a game starts): 9 or
// less 0, 10..12 1, 13..15 keeps a level of 1 or more, else 1, more keeps 2.
// A change waits until 2000 ms after the last (0x7b5678, GetTickCount: the
// first is never held here).
struct LightQuality {
    int level = 0;                         // 0x7b567c
    std::uint32_t changed_ms = 0;          // 0x7b5678
    bool changed = false;
    FrameRate rate;
    bool counting = false;
    // A frame drawn at `now_ms`: the quality to light it with.
    int frame(int option, std::uint32_t now_ms);
};

// A light's radius in eighths at quality 0: another player's (type 0, not the player's own unit) over 15 is 16,
// a type 1 one (monsters', missiles') 8, a type 3 one 0 (not stamped).
[[nodiscard]] int light_radius8(int quality, int type, bool own, int radius8);

struct Rng;

// A monster's light radius, subtiles. `unique`: a champion, a unique or a superunique, not a minion.
[[nodiscard]] int monster_light(int row_light, bool unique, bool evil_in_open_den);

// The radius a flickering missile's light heads for next (Missiles.txt Light and Flicker), from the one it has.
[[nodiscard]] int flicker_to(int radius, int heading, int light, int flicker, Rng& seed);

// One near room, in act tiles, and the light its subtiles take.
struct BorderRoom { int x = 0, y = 0, width = 0, height = 0, light = 0; LightColour colour{}; };

// A light's reach to a point dx, dy off it, in eighths (FUN_004740d0): 0.96 · the longer side + 0.4 · the
// shorter, in 1/1024ths.
constexpr int light_distance(int dx, int dy) {
    const int along = dx < 0 ? -dx : dx, across = dy < 0 ? -dy : dy;
    return int(unsigned(std::max(along, across) * 0x3d7 + std::min(along, across) * 0x197) >> 10);
}

// Two lights' colours by their intensities (FUN_004747c0).
[[nodiscard]] LightColour mixed_colour(LightColour held, int held_light, LightColour added, int added_light);

// The client's light grid (0x7b0e68): subtiles around the player
// (FUN_00475800), an intensity each. Positions are in eighths of a
// subtile, the way lights hold them (unit position >> 13, + 4).
// game.exe's is 48 x 48 (±24 subtiles): a light further off adds nothing
// and the view's corners at 800 x 600 read the clamped edge (bugs.md #11).
// d2d sizes it to the view plus the widest light instead (kGame for
// game.exe's).
struct LightGrid {
    static constexpr int kGame = 48;
    int grid_size = kGame;                             // entries a side
    int origin_x = 0, origin_y = 0;                        // the subtile of entry (0, 0)
    std::vector<std::uint8_t> values = std::vector<std::uint8_t>(std::size_t(kGame * kGame));
    std::vector<std::uint8_t> blocked = std::vector<std::uint8_t>(std::size_t(kGame * kGame));   // subtiles whose collision has 0x22 (FUN_004756d0)
    std::vector<LightColour> colours;                  // with coloured light, each entry's; else empty
    [[nodiscard]] bool is_blocked(int subtile_x, int subtile_y) const {   // FUN_00474a30: off the grid counts as blocked
        const int grid_x = subtile_x - origin_x, grid_y = subtile_y - origin_y;
        return grid_x < 0 || grid_y < 0 || grid_x >= grid_size || grid_y >= grid_size || blocked[std::size_t(grid_y * grid_size + grid_x)];
    }
    // Centred on the player's subtile, all at the ambient.
    void reset(int player_x, int player_y, int ambient, int size = kGame) {
        grid_size = size;
        origin_x = player_x - grid_size / 2; origin_y = player_y - grid_size / 2;
        values.resize(std::size_t(grid_size * grid_size));
        blocked.resize(std::size_t(grid_size * grid_size));
        fill(0, grid_size - 1, 0, grid_size - 1, std::clamp(ambient, 0, 255));
        colours.clear();
    }
    // Coloured light from here to the next reset, all at the ambient's colour.
    void take_colours(LightColour ambient) { colours.assign(values.size(), ambient); }
    // Entries rows first_row..last_row by columns first_col..last_col, both ends in, at `value`, none blocked.
    void fill(int first_row, int last_row, int first_col, int last_col, int value);
    // Cells under each room take that room's light.
    void paint_border_rooms(int world_x, int world_y, std::span<const BorderRoom> rooms);
    [[nodiscard]] int at(int subtile_x, int subtile_y) const { return values[entry_at(subtile_x, subtile_y)]; }
    // The entry's light in its colour.
    [[nodiscard]] LightColour lit(int subtile_x, int subtile_y) const {
        const auto entry = entry_at(subtile_x, subtile_y);
        return lit_colour(values[entry], colours[entry]);
    }
    // FUN_00475aa0: the entry for a subtile, clamped to the edge.
    [[nodiscard]] std::size_t entry_at(int subtile_x, int subtile_y) const;
    // FUN_004747c0: a light's share into the entry at (x, y), capped at 255.
    void add(int x, int y, int amount, LightColour colour = {}) {
        const int grid_x = (x >> 3) - origin_x, grid_y = (y >> 3) - origin_y;
        if (grid_x < 0 || grid_y < 0 || grid_x >= grid_size || grid_y >= grid_size) return;
        const auto place = std::size_t(grid_y * grid_size + grid_x);
        auto& entry = values[place];
        const int before = entry;
        entry = std::uint8_t(std::min(255, before + amount));
        if (!colours.empty()) colours[place] = mixed_colour(colours[place], before, colour, amount);
    }
    // A light at (x, y), radius r, intensity i: each entry of its square takes (r − d) · i / r, d the distance.
    void stamp(int x, int y, int radius, int intensity, LightColour colour = {});
    // A light that walls shadow: shade_square round it, then stamp_shaded.
    void stamp_shadowed(int x, int y, int radius, int intensity, LightColour colour = {});
    // The shade over a light's square, side ((radius * 2) >> 3) + 1 a side,
    // row by row (FUN_00474d70; FUN_004750f0 keeps it for a static light).
    // Round the light's subtile, 64 x 64: each blocked subtile 16
    // (FUN_00474a70); then ring by ring outward from ring 2, each subtile
    // takes the shade of its neighbour toward the light, or a blend of the
    // two by the angle (FUN_00474b50 / FUN_00474c00) — a blocked neighbour
    // passes its 16 on. `blocked(subtile x, y)`: its collision has 0x22.
    // `from_corner`: sampled from the square's corner as the player's stamp does, else centred on the light's subtile.
    template <class Blocked> static std::vector<int> shade_square(int x, int y, int radius, Blocked&& blocked, bool from_corner = false) {
        constexpr int kShadeGrid = 64, kShadeCenter = 32;
        // A square that leaves the 64 x 64 (radius 248 and up) is none here; game.exe's overruns
        // its buffers (lighting.md "Static-light shadow cache"), and d2d's lights stop at 18 x 8.
        if (radius < 1 || radius >> 3 >= kShadeCenter - 1) return {};
        std::vector<int> blocking(kShadeGrid * kShadeGrid, 0), shaded(kShadeGrid * kShadeGrid, 0);
        const int light_x = x >> 3, light_y = y >> 3, radius_cells = radius >> 3, side = radius * 2 >> 3;   // the light's square
        // FUN_00474a70 (the player's) samples from ((x − x & 7) − radius) >> 3, a subtile up and left of
        // (x >> 3) − radius_cells unless the radius is a multiple of 8; FUN_004750f0 (a static light's) round the
        // light's own subtile.
        const int square_x = from_corner ? ((x - (x & 7)) - radius) >> 3 : light_x - radius_cells;
        const int square_y = from_corner ? ((y - (y & 7)) - radius) >> 3 : light_y - radius_cells;
        for (int row = 0; row <= side; ++row)
            for (int col = 0; col <= side; ++col)
                blocking[std::size_t((kShadeCenter - radius_cells + row) * kShadeGrid + kShadeCenter - radius_cells + col)] = blocked(square_x + col, square_y + row) ? 16 : 0;
        auto cell = [&](int idx) { return blocking[std::size_t(idx)] ? blocking[std::size_t(idx)] : shaded[std::size_t(idx)]; };
        auto shade = [&](int from_x, int from_y, int row, int col) {
            int dx = x - from_x, dy = y - from_y;
            if (dx == 0 && dy == 0) return;
            const int step_x = dx < 0 ? -1 : 1, step_y = dy < 0 ? -1 : 1;
            dx = std::abs(dx); dy = std::abs(dy);
            const int cell_index = row * kShadeGrid + col;
            int value = 0;
            if (dx == 0) value = cell((row + step_y) * kShadeGrid + col);
            else if (dy == 0) value = cell(cell_index + step_x);
            else if (dy <= dx) { const int fraction = (dy << 8) / dx; value = ((256 - fraction) * cell(cell_index + step_x) + fraction * cell((row + step_y) * kShadeGrid + col + step_x)) >> 8; }
            else { const int fraction = (dx << 8) / dy; value = ((256 - fraction) * cell((row + step_y) * kShadeGrid + col) + fraction * cell((row + step_y) * kShadeGrid + col + step_x)) >> 8; }
            shaded[std::size_t(cell_index)] = value;
        };
        if (radius_cells >= 2)
            for (int ring = 2; ring <= radius_cells; ++ring) {
                const int top = light_y * 8 + 4 - ring * 8, bottom = light_y * 8 + 4 + ring * 8, left = light_x * 8 + 4 - ring * 8, right = light_x * 8 + 4 + ring * 8;
                for (int j = 0; j <= ring; ++j) {
                    const int ring_left = light_x * 8 + 4 - j * 8, ring_right = light_x * 8 + 4 + j * 8, ring_up = light_y * 8 + 4 - j * 8, ring_down = light_y * 8 + 4 + j * 8;
                    shade(ring_left, top, kShadeCenter - ring, kShadeCenter - j);    shade(ring_right, top, kShadeCenter - ring, kShadeCenter + j);
                    shade(ring_left, bottom, kShadeCenter + ring, kShadeCenter - j); shade(ring_right, bottom, kShadeCenter + ring, kShadeCenter + j);
                    shade(right, ring_up, kShadeCenter - j, kShadeCenter + ring);  shade(right, ring_down, kShadeCenter + j, kShadeCenter + ring);
                    shade(left, ring_up, kShadeCenter - j, kShadeCenter - ring);   shade(left, ring_down, kShadeCenter + j, kShadeCenter - ring);
                }
            }
        std::vector<int> square(std::size_t((side + 1) * (side + 1)));
        for (int row = 0; row <= side; ++row)
            for (int col = 0; col <= side; ++col)
                square[std::size_t(row * (side + 1) + col)] = shaded[std::size_t((kShadeCenter - radius_cells + row) * kShadeGrid + kShadeCenter - radius_cells + col)];
        return square;
    }
    // The light scaled by (8 − shade / 2) / 8 over its square, nothing where
    // the shade is 16 (FUN_00474d70's stamp; FUN_00475420 from the cache).
    void stamp_shaded(int x, int y, int radius, int intensity, std::span<const int> square, LightColour colour = {}) {
        if (radius < 1 || radius > 255) return;
        const int side = radius * 2 >> 3;
        if (square.size() != std::size_t((side + 1) * (side + 1))) return;
        const int step = (intensity << 16) / radius;
        const int sx0 = (x - (x & 7)) - radius, sy0 = (y - (y & 7)) - radius;
        for (int row = 0; row <= side; ++row)
            for (int col = 0; col <= side; ++col) {
                const int shading = square[std::size_t(row * (side + 1) + col)];
                if (shading >= 16) continue;
                const int cell_x = sx0 + col * 8, cell_y = sy0 + row * 8;
                const int distance = light_distance(x - cell_x, y - cell_y);
                if (const int strength = ((radius - distance) * step >> 16) * (8 - (shading >> 1)) >> 3; strength > 0) add(cell_x, cell_y, strength, colour);
            }
    }
};

}  // namespace d2d::rules
