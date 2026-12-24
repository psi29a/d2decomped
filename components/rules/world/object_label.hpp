// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

namespace d2d::rules {

struct LabelledObject { bool door = false, shrine = false, locked = false; int shrine_row = 0; };

// The string an object is called by in `mode` (FUN_00464a60), 0 its Objects.txt Name: a door by whether it's shut (0),
// blocked (4, 5), locked (6) or open, a shrine by its Shrines.txt row, a locked chest as one.
constexpr int object_label_string(const LabelledObject& object, int mode) {
    if (object.door) return mode == 0 ? 0xc99 : mode == 6 ? 0xc9d : mode == 4 || mode == 5 ? 0xc9c : 0xc9b;
    if (object.shrine) return 0x2a39 + object.shrine_row;
    return object.locked ? 0xcbe : 0;
}

}  // namespace d2d::rules
