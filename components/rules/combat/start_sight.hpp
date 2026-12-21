// SPDX-License-Identifier: GPL-3.0-or-later
// A skill start's line test, Skills.txt lineofsight — game.exe 1.14d
// FUN_0056f640 (server) and FUN_004c6140 (client) (tools/emu/skill_sight.py).
#pragma once

#include <monsters.hpp>

#include <optional>

namespace d2d::rules {

// The collision mask a lineofsight value asks (record +0x18f): none for 0,
// 1..5 the masks 4, 0x1c09, 0x180, 0x804, 0x805; any other refuses the start.
// Stock 1.14d uses only 4 (48 rows).
constexpr std::optional<int> start_sight_mask(int lineofsight) {
    switch (lineofsight) {
        case 1: return 4;
        case 2: return 0x1c09;
        case 3: return 0x180;
        case 4: return 0x804;
        case 5: return 0x805;
        default: return std::nullopt;
    }
}

// May the skill start? With a lineofsight, a target point (FUN_0056d2c0: the
// target unit's subtile, else the path's) with neither coordinate 0 must see
// the caster: rules::sight_blocked from the point to the caster, no sizes,
// over `blocked(x, y, mask)` (FUN_00645950 -> FUN_0064e260). A point with a
// 0 coordinate skips the test.
template <class Blocked>
bool start_sight_open(int lineofsight, int target_x, int target_y, int caster_x, int caster_y, Blocked&& blocked) {
    if (lineofsight == 0 || target_x == 0 || target_y == 0) return true;
    const auto mask = start_sight_mask(lineofsight);
    if (!mask) return false;
    return !sight_blocked(target_x, target_y, 0, caster_x, caster_y, 0, [&](int at_x, int at_y) { return blocked(at_x, at_y, *mask); });
}

}  // namespace d2d::rules
