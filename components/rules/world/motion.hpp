// SPDX-License-Identifier: GPL-3.0-or-later
// A unit's motion record as a client missile's launch sets it (gfx.md "The
// motion record"), and where its draw offsets stand after some steps.
#pragma once

#include <array>
#include <cstddef>
#include <cstdint>

namespace d2d::rules {

// Position and velocity in whole units (FUN_004da1d0 / FUN_004da200 shift
// them << 11 into the record's 21.11); no acceleration, no target, arrival
// limits 0 (FUN_004da000 zeroes them).
struct MotionRecord {
    std::array<std::int32_t, 3> position{}, velocity{};
    [[nodiscard]] constexpr bool none() const { return position == std::array<std::int32_t, 3>{} && velocity == std::array<std::int32_t, 3>{}; }
};

// The record's draw offsets (+0x34..+0x3c), in pixels: x and y right and
// down the screen, z its height negated.
struct MotionDraw { int x = 0, y = 0, z = 0; };

// FUN_004da350 run `steps` times on the record (flags 0: neither thrown,
// bouncing nor following its owner): the position moves by the velocity
// until x, y and z (each >> 11) are all at or below 0, where it stops at 0;
// then x and y >> 11 go through pair_project (FUN_00643290: (x - y) >> 1,
// (x + y) >> 2) and z >> 11 is negated. Before its first step the record's
// offsets are FUN_004da000's zeros.
[[nodiscard]] constexpr MotionDraw motion_draw(const MotionRecord& motion, int steps) {
    if (steps <= 0 || motion.none()) return {};
    std::array<std::int64_t, 3> raw{};
    for (std::size_t axis = 0; axis < 3; ++axis) raw[axis] = std::int64_t(motion.position[axis]) << 11;
    for (int step = 0; step < steps; ++step) {
        for (std::size_t axis = 0; axis < 3; ++axis) raw[axis] = std::int32_t(raw[axis] + (std::int64_t(motion.velocity[axis]) << 11));
        if ((raw[0] >> 11) <= 0 && (raw[1] >> 11) <= 0 && (raw[2] >> 11) <= 0) { raw = {}; break; }
    }
    const int at_x = int(raw[0] >> 11), at_y = int(raw[1] >> 11);
    return { (at_x - at_y) >> 1, (at_x + at_y) >> 2, -int(raw[2] >> 11) };
}

// Where FUN_00471620 draws a unit without perspective (0x47172a..0x471767):
// its spot plus half the drawn z (truncated) on both screen x and y, then
// the drawn x and y. A height draws up and to the left.
struct ScreenShift { int x = 0, y = 0; };
[[nodiscard]] constexpr ScreenShift motion_screen(const MotionDraw& drawn) {
    const int half_z = drawn.z / 2;
    return { drawn.x + half_z, drawn.y + half_z };
}

}  // namespace d2d::rules
