// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of light.hpp's functions, with the research behind each.
#include "light.hpp"
#include "light_colour.hpp"

#include <rules.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <span>

namespace d2d::rules {

// A light's radius in eighths at quality 0 (FUN_004748d0's head): another
// player's (type 0, not the player's own unit) over 15 is 16, a type 1 one
// (missiles', a cast's) 8, a type 3 one 0 (not stamped). Other qualities
// and types keep it.
int light_radius8(int quality, int type, bool own, int radius8) {
    if (quality != 0 || radius8 <= 0) return radius8;              // 0: not stamped at all (radius - 1 over 0xfe)
    if (type == 0 && !own && radius8 > 15) return 16;
    if (type == 1) return 8;
    return type == 3 ? 0 : radius8;
}

// FUN_004ae210, then FUN_004ad020's fixed mod 3 (FUN_004acc70). Its colour (the row's, a champion's three draws) isn't drawn.
int monster_light(int row_light, bool unique, bool evil_in_open_den) {
    if (unique) return 7;
    return evil_in_open_den ? 3 : row_light;
}

// FUN_004cd1c0, each frame of a missile whose row has a Flicker.
int flicker_to(int radius, int heading, int light, int flicker, Rng& seed) {
    if (flicker <= 0 || radius < light) return heading;
    const int next = light + int(seed(flicker));
    return next > 0 ? std::min(next, 18) : heading;
}



// The Day is the act's environment record (dungeon +4, FUN_0061aa60), which FUN_0061c240 writes
// and FUN_0061c0e0 reads.
// S->C 0x53 (FUN_0061c240): the phase, the time (past a day: 0) and the
// eclipse; going dark starts from the sun's light and dims a step.
auto Day::set(int new_phase, int new_time, bool dark) -> void {
    phase = std::clamp(new_phase, 0, 5);
    time = new_time > 360 * kDayScale ? 0 : std::max(new_time, 0);
    dimmed = sun();
    eclipse = dark;
    if (eclipse) dim();
}

auto FrameRate::tick(std::uint32_t now_ms) -> void {
    if (now_ms - since_ms <= 3000) return;
    fps = frames / 3;
    debug_rate = debug_frames / 3;
    since_ms = now_ms;
    frames = debug_frames = 0;
}

// A frame drawn at `now_ms`: the quality to light it with. `option` stands for the two words the Video
// Options row sets (FUN_0047cf80: 0x72da50, and 0x72a348 through FUN_004ccf20); 0x72a348 (FUN_004ccf30)
// is clear for Low, so Low lights at 0.
auto LightQuality::frame(int option, std::uint32_t now_ms) -> int {
    if (!counting) { counting = true; rate.since_ms = now_ms; }
    rate.tick(now_ms);
    ++rate.frames;
    int wanted = option > 0 ? 2 : 0;
    if (option > 0) {                    // fps: FUN_0044dae0's DAT_007a04a8 (0x47579d)
        if (rate.fps <= 9) wanted = 0;
        else if (rate.fps <= 12) wanted = 1;
        else if (rate.fps <= 15) { if (level >= 1) return level; wanted = 1; }
    }
    if (wanted != level) {
        if (changed && now_ms - changed_ms <= 2000) return level;
        changed = true; changed_ms = now_ms; level = wanted;
    }
    return wanted;
}

// Cells under each room take that room's light (FUN_00474610, then each
// other room of FUN_00619730). A tile is 5 subtiles. The grid starts as
// the player's room, so same-level rooms are not passed in.
auto LightGrid::paint_border_rooms(int world_x, int world_y, std::span<const BorderRoom> rooms) -> void {
    auto act_tile = [](int subtile) {
        const int tile = subtile / 5;
        const int remainder = subtile % 5;
        return remainder != 0 && subtile < 0 ? tile - 1 : tile;
    };
    for (const BorderRoom& room : rooms) {
        if (room.width <= 0 || room.height <= 0) continue;
        const auto room_light = std::uint8_t(std::clamp(room.light, 0, 255));
        for (int row = 0; row < grid_size; ++row) {
            for (int column = 0; column < grid_size; ++column) {
                const int tile_x = world_x + act_tile(origin_x + column);
                const int tile_y = world_y + act_tile(origin_y + row);
                if (tile_x < room.x || tile_y < room.y || tile_x >= room.x + room.width || tile_y >= room.y + room.height) continue;
                values[std::size_t(row * grid_size + column)] = room_light;
                if (!colours.empty()) colours[std::size_t(row * grid_size + column)] = room.colour;
            }
        }
    }
}

// FUN_004744b0: its low byte into each entry's intensity, the blocked byte cleared (the whole first dword); a
// row range or column range that's empty fills nothing.
auto LightGrid::fill(int first_row, int last_row, int first_col, int last_col, int value) -> void {
    for (int row = first_row; row <= last_row; ++row)
        for (int col = first_col; col <= last_col; ++col) {
            values[std::size_t(row * grid_size + col)] = std::uint8_t(value & 0xff);
            blocked[std::size_t(row * grid_size + col)] = 0;
        }
}

auto LightGrid::entry_at(int subtile_x, int subtile_y) const -> std::size_t {
    return std::size_t(std::clamp(subtile_y - origin_y, 0, grid_size - 1) * grid_size + std::clamp(subtile_x - origin_x, 0, grid_size - 1));
}

// Each channel's sum weighted by the intensities, times 0x10000 / the new intensity (0x7b0a68, FUN_00475b40), >> 16.
auto mixed_colour(LightColour held, int held_light, LightColour added, int added_light) -> LightColour {
    const int total = std::min(255, held_light + added_light);
    const auto share = total > 0 ? std::uint32_t(0x10000 / total) : 0U;
    const auto channel = [&](std::uint8_t was, std::uint8_t more) {
        return std::uint8_t(std::min(255U, (std::uint32_t(was) * std::uint32_t(held_light) + std::uint32_t(more) * std::uint32_t(added_light)) * share >> 16));
    };
    return { channel(held.red, added.red), channel(held.green, added.green), channel(held.blue, added.blue) };
}

// FUN_0061bce0: from the phase's colour (0x7443f0; the eclipse's 0x744480; Act 4's 0x744438, eclipse or not) toward the
// next one's by the time between them, each channel's low byte. Level 120's is fixed (FUN_0061c0b0's caller).
auto Day::colour(int act, int level_id) const -> LightColour {
    using Colours = std::array<LightColour, 6>;
    static constexpr Colours kDays{ { { 125, 144, 243 }, { 208, 184, 131 }, { 255, 255, 255 }, { 255, 255, 255 }, { 194, 152, 193 }, { 125, 144, 243 } } };
    static constexpr Colours kAct4{ { { 243, 70, 243 }, { 208, 184, 131 }, { 255, 20, 20 }, { 255, 255, 30 }, { 20, 152, 193 }, { 125, 144, 243 } } };
    static constexpr Colours kEclipsed{ { { 0, 30, 243 }, { 0, 30, 244 }, { 0, 30, 243 }, { 0, 30, 243 }, { 0, 30, 244 }, { 0, 30, 243 } } };
    if (level_id == 0x78) return { 245, 240, 255 };
    const auto& starts = act == 3 ? kAct4Eclipse : eclipse ? kEclipse : kDay;
    const auto& colours = act == 3 ? kAct4 : eclipse ? kEclipsed : kDays;
    const auto from = std::size_t(phase), onto = std::size_t((phase + 1) % 6);
    const int since = time - starts[from].start * kDayScale, whole = (starts[onto].start - starts[from].start) * kDayScale;
    const double done = double(since) / double(whole);
    const auto channel = [&](std::uint8_t first, std::uint8_t last) { return std::uint8_t(first + int(double(last - first) * done + 0.5)); };
    return { channel(colours[from].red, colours[onto].red), channel(colours[from].green, colours[onto].green), channel(colours[from].blue, colours[onto].blue) };
}

// A light at (x, y), radius r, intensity i (FUN_004748d0): each entry
// of its square takes (r − d) · i / r, d the distance (FUN_004740d0:
// 0.96 · the longer side + 0.4 · the shorter, in 1/1024ths).
auto LightGrid::stamp(int x, int y, int radius, int intensity, LightColour colour) -> void {
    if (radius < 1 || radius > 255) return;
    const int step = (intensity << 16) / radius, side = radius * 2 >> 3;   // the light's square
    const int start_x = (x - (x & 7)) - radius, start_y = (y - (y & 7)) - radius;
    for (int row = 0; row <= side; ++row)
        for (int col = 0; col <= side; ++col) {
            const int cell_x = start_x + col * 8, cell_y = start_y + row * 8;
            const int distance = light_distance(x - cell_x, y - cell_y);
            if (const int strength = (radius - distance) * step >> 16; strength > 0) add(cell_x, cell_y, strength, colour);
        }
}

// A light that walls shadow (types 0: the player, objects; FUN_00474d70
// at light quality 2): shade_square round it, then stamp_shaded.
auto LightGrid::stamp_shadowed(int x, int y, int radius, int intensity, LightColour colour) -> void {
    stamp_shaded(x, y, radius, intensity, shade_square(x, y, radius, [&](int subtile_x, int subtile_y) { return is_blocked(subtile_x, subtile_y); }, true), colour);
}

}
