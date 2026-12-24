// SPDX-License-Identifier: GPL-3.0-or-later
// Trapped souls (FUN_005869f0, its event 9 FUN_00585ce0), stashes
// (LAB_00583f10, its event 10 LAB_00586850) and evil urns (FUN_00586520):
// tools/emu/clickables.py runs game.exe's own over tests/clickables_cases.inc.
#include "clickables.hpp"

#include "rules.hpp"

#include <cstdint>

namespace d2d::rules {

// 0x5865a6..0x5865dd: unsigned, the low word of the step.
SpikeStep spike_step(int state, int mode, bool touched, int frames_op) {
    if (state == 0) return touched ? SpikeStep{ .state = 1, .next_frames = 25 } : SpikeStep{};
    if (state == 1) return { .state = touched ? 2 : 0, .mode = touched ? 1 : -1, .next_frames = frames_op + 1 };
    if (mode != 0) return { .mode = 0 };
    return { .state = state };
}

bool urn_raises(Rng& objects, int parm7) {
    return objects.next() % 255 <= std::uint32_t(parm7);
}

}  // namespace d2d::rules
