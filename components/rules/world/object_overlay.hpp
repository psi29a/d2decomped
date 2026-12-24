// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

namespace d2d::rules {

// The looping overlay an object with Objects.txt's Overlay wears in `mode` (FUN_004bc8d0), -1 none: horadric_light on the
// staff's orifice and on the darkened sun altar, multigleam on the sparkling chests while they're shut.
constexpr int object_overlay(int object_id, int mode) {
    constexpr int kHoradricLight = 0xb6, kMultigleam = 0x47;
    switch (object_id) {
        case 152: return kHoradricLight;
        case 149: return mode == 1 ? kHoradricLight : -1;
        case 354: case 355: case 356: case 397: case 405: case 406: case 407: case 455: return mode == 0 ? kMultigleam : -1;
        default: return -1;
    }
}

}  // namespace d2d::rules
