// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A client missile's motion record, launched and stepped (FUN_004da350), against stock 1.14d's own
// run by tools/emu/motion_draw.py (motion_draw_cases.inc): Meteor's fall, Blizzard's shards and
// random launches. Then where the draw puts the offsets (FUN_00471620 without perspective).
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
    // Half the drawn z, truncated toward 0, on both screen axes: Meteor's first frame up and to the left.
    const auto first = d2d::rules::motion_screen({ -435, -218, -1450 });
    assert(first.x == -1160 && first.y == -943);
    const auto odd = d2d::rules::motion_screen({ 0, 0, -25 });
    assert(odd.x == -12 && odd.y == -12);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_motion_draw: %s\n", error.what());
    return 1;
}
