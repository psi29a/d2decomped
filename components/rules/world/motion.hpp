// SPDX-License-Identifier: GPL-3.0-or-later
// A unit's motion record as a client missile's launch sets it (gfx.md "The
// motion record"), and where its draw offsets stand after some steps.
#pragma once

#include <array>
#include <cstdint>

namespace d2d::rules {

// Up `height` whole units and back down over `frames` ticks (FUN_004da5b0; 0 none), pulled by `pull`, raw 21.11
// (FUN_004da250; 0 its default). `ends`: it stops for good as the ticks run out, over the ground or not. With
// `bounces` over 0 (FUN_004da2f0) a ground hit throws it up again at `keep` % of its speed; the one after them stops it.
struct Toss {
    std::int32_t height = 0, frames = 0, pull = 0;
    bool ends = true;
    std::int32_t bounces = 0, keep = 0;
    friend constexpr bool operator==(const Toss&, const Toss&) = default;
};

// Position and velocity in whole units (FUN_004da1d0 / FUN_004da200 shift
// them << 11 into the record's 21.11), which a toss replaces. `pull`: the
// height's acceleration, raw 21.11 (FUN_004da250 with 0). It stops at
// `limit`, whole units (FUN_004da2a0), once it's all at or under it, or,
// `until_over` (FUN_004da6e0), at or over it. `ahead`: the steps its maker
// runs before its first tick (FUN_004cd540's flag 0x100 runs one); `from`:
// the step this was set at (a client do that sets it anew in flight).
// 0x4da0b0, 0x4da0d0, 0x4da0f0, 0x4da110, 0x4da130, 0x4da150, 0x4da1b0: its getters.
struct MotionRecord {
    std::array<std::int32_t, 3> position{}, velocity{};
    Toss toss;
    std::int32_t ahead = 0;
    std::int32_t pull = 0;
    std::array<std::int32_t, 3> limit{};
    bool until_over = false;
    std::int32_t from = 0;
    [[nodiscard]] constexpr bool none() const { return position == std::array<std::int32_t, 3>{} && velocity == std::array<std::int32_t, 3>{} && pull == 0 && toss.frames == 0; }
};

// The record's draw offsets (+0x34..+0x3c), in pixels: x and y right and
// down the screen, z its height negated.
struct MotionDraw { int x = 0, y = 0, z = 0; };

// Where the record stands after some steps: its draw, the bounces it has left (FUN_004da320) and its place, whole units.
struct MotionState { MotionDraw draw; int bounces = 0; std::array<int, 3> place{}; };

[[nodiscard]] MotionState motion_after(const MotionRecord& motion, int steps);
[[nodiscard]] inline MotionDraw motion_draw(const MotionRecord& motion, int steps) { return motion_after(motion, steps).draw; }

// A leap `apart` subtiles off (FUN_006417f0's distance) at `velocity`, whole 1/16 subtiles a frame.
[[nodiscard]] Toss leap_toss(int apart, int velocity);

// Where it's drawn, off its spot's place on the screen: a height straight up.
struct ScreenShift { int x = 0, y = 0; };
[[nodiscard]] constexpr ScreenShift motion_screen(const MotionDraw& drawn) { return { drawn.x, drawn.y + drawn.z }; }
// ... and its shadow: half the height (truncated) up and to the left.
[[nodiscard]] constexpr ScreenShift motion_shadow(const MotionDraw& drawn) { return { drawn.x + drawn.z / 2, drawn.y + drawn.z / 2 }; }

}  // namespace d2d::rules
