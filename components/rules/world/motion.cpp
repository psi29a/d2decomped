// SPDX-License-Identifier: GPL-3.0-or-later
#include "motion.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>

namespace d2d::rules {

namespace {

// game.exe's registers wrap.
constexpr std::int32_t wrapped(std::int64_t value) { return std::int32_t(std::uint32_t(value)); }

}  // namespace

// FUN_004da350 run `steps` times (flags 2 and 4 as the toss has them, never 0x10, following its owner; 0x20 is until_over): the
// position moves by the velocity, then the velocity by the acceleration. d2d's record has no x or y pull: none does. A counted toss that has run out stops, back
// over its spot. With bounces, z at or below 0 turns the speed round, truncated; without, the record stops at its
// limits once x, y and z (each >> 11) are all at or below theirs (0x20: at or above). Then x and y >> 11 go through pair_project (FUN_00643290:
// (x - y) >> 1, (x + y) >> 2) and z >> 11 is negated. Before its first step the offsets are FUN_004da000's zeros.
MotionState motion_after(const MotionRecord& motion, int steps) {
    const Toss& toss = motion.toss;
    MotionState out{ {}, toss.bounces };
    steps += motion.ahead - motion.from;
    out.place = motion.position;
    if (toss.frames > 0) out.place = { 0, 0, toss.height };
    if (steps <= 0 || motion.none()) return out;
    std::array<std::int32_t, 3> raw{}, velocity{};
    std::int32_t pull = 0;
    if (toss.frames > 0) {
        pull = toss.pull != 0 ? toss.pull : -0x1000;
        raw[2] = wrapped(std::int64_t(toss.height) << 11);
        const std::int32_t fallen = wrapped(std::int64_t(wrapped(std::int64_t(pull) * toss.frames)) * toss.frames);
        velocity[2] = wrapped(-(std::int64_t(toss.height) << 11) - fallen / 2) / toss.frames;
    } else
        for (std::size_t axis = 0; axis < 3; ++axis) {
            raw[axis] = wrapped(std::int64_t(motion.position[axis]) << 11);
            velocity[axis] = wrapped(std::int64_t(motion.velocity[axis]) << 11);
        }
    if (toss.frames <= 0) pull = motion.pull;
    int left = toss.frames;
    for (int step = 0; step < steps; ++step) {
        bool stopped = false;
        for (std::size_t axis = 0; axis < 3; ++axis) raw[axis] = wrapped(std::int64_t(raw[axis]) + velocity[axis]);
        velocity[2] = wrapped(std::int64_t(velocity[2]) + pull);
        if (toss.frames > 0 && toss.ends && left-- == 0) stopped = true;
        if (toss.frames > 0 && toss.bounces > 0) {
            if ((raw[2] >> 11) <= 0) {
                velocity[2] = wrapped(std::int64_t(toss.keep) * velocity[2]) / -100;
                raw[2] = 0;
                if (out.bounces == 0) stopped = true;
                else --out.bounces;
            }
        } else {
            bool there = true;
            for (std::size_t axis = 0; axis < 3; ++axis) there = there && (motion.until_over ? (raw[axis] >> 11) >= motion.limit[axis] : (raw[axis] >> 11) <= motion.limit[axis]);
            if (there) {
                for (std::size_t axis = 0; axis < 3; ++axis) raw[axis] = wrapped(std::int64_t(motion.limit[axis]) << 11);
                stopped = true;
            }
        }
        if (stopped) break;
    }
    const int at_x = raw[0] >> 11, at_y = raw[1] >> 11;
    out.place = { at_x, at_y, raw[2] >> 11 };
    out.draw = { (at_x - at_y) >> 1, (at_x + at_y) >> 2, -(raw[2] >> 11) };
    return out;
}

// FUN_004c8670: the frames there, less one; its pull 270 less a subtile than 8462 under 27 (0x6dae70), at least 500.
Toss leap_toss(int apart, int velocity) {
    if (velocity <= 0) return {};
    apart = std::max(apart, 1);
    const int frames = (apart << 16) / (velocity << 12);
    const int pull = apart < 27 ? 8462 - 270 * apart : 1224 - 72 * apart;
    return { 0, std::max(frames > 1 ? frames - 1 : frames, 1), -std::max(pull, 500) };
}

}  // namespace d2d::rules
