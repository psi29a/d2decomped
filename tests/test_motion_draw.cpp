// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A client missile's motion record, launched and stepped (FUN_004da350), against stock 1.14d's own
// run by tools/emu/motion_draw.py (motion_draw_cases.inc): Meteor's fall, Blizzard's shards and
// random launches; and its throws (motion_toss_cases.inc, --toss) and a leap's (motion_leap_cases.inc, --leap). Then where the draws put the offsets, without perspective.
#include <motion.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    struct Case { int x, y, z, vx, vy, vz, steps, draw_x, draw_y, draw_z; };
    const Case cases[] = {
#include "motion_draw_cases.inc"
    };
    for (const auto& row : cases) {
        const d2d::rules::MotionRecord motion{ { row.x, row.y, row.z }, { row.vx, row.vy, row.vz } };
        const auto drawn = d2d::rules::motion_draw(motion, row.steps);
        assert(drawn.x == row.draw_x && drawn.y == row.draw_y && drawn.z == row.draw_z);
    }
    // One with a pull on its height that stops at a limit, from either side (motion_limit_cases.inc, --limit).
    struct Limited { int height, vz, pull, limit_x, limit_y, limit_z, over, steps, draw_x, draw_y, draw_z; };
    const Limited limits[] = {
#include "motion_limit_cases.inc"
    };
    for (const auto& row : limits) {
        d2d::rules::MotionRecord motion;
        motion.position[2] = row.height; motion.velocity[2] = row.vz; motion.pull = row.pull;
        motion.limit = { row.limit_x, row.limit_y, row.limit_z };
        motion.until_over = row.over != 0;
        const auto drawn = d2d::rules::motion_draw(motion, row.steps);
        assert(drawn.x == row.draw_x && drawn.y == row.draw_y && drawn.z == row.draw_z);
        motion.from = 7;                                             // set in flight: its steps count from there
        assert(d2d::rules::motion_draw(motion, row.steps + 7).z == row.draw_z);
    }
    struct Thrown { int height, frames, pull; bool ends; int bounces, keep, steps, draw_x, draw_y, draw_z, left; };
    const Thrown throws[] = {
#include "motion_toss_cases.inc"
    };
    for (const auto& row : throws) {
        d2d::rules::MotionRecord motion;
        motion.toss = { row.height, row.frames, row.pull, row.ends, row.bounces, row.keep };
        const auto after = d2d::rules::motion_after(motion, row.steps);
        assert(after.draw.x == row.draw_x && after.draw.y == row.draw_y && after.draw.z == row.draw_z && after.bounces == row.left);
        // A step its maker runs is one of them.
        motion.ahead = 1;
        assert(row.steps == 0 || d2d::rules::motion_draw(motion, row.steps - 1).z == row.draw_z);
    }
    struct Leap { int apart, velocity, frames, pull; };
    const Leap leaps[] = {
#include "motion_leap_cases.inc"
    };
    for (const auto& row : leaps) assert((d2d::rules::leap_toss(row.apart, row.velocity) == d2d::rules::Toss{ 0, row.frames, row.pull }));
    // Meteor's first frame: the sprite its whole height up (FUN_00471ec0), a shadow half of it, truncated, on both
    // screen axes (FUN_00471620).
    const auto first = d2d::rules::motion_screen({ -435, -218, -1450 });
    assert(first.x == -435 && first.y == -1668);
    const auto below = d2d::rules::motion_shadow({ -435, -218, -1450 });
    assert(below.x == -1160 && below.y == -943);
    const auto odd = d2d::rules::motion_shadow({ 0, 0, -25 });
    assert(odd.x == -12 && odd.y == -12);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_motion_draw: %s\n", error.what());
    return 1;
}
