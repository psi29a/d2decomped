// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <algorithm>

namespace d2d::rules {

// A monster breath's end, from its cast's start (srvstfunc 53, FUN_005cc240): calc2 frames on, at least 1.
constexpr int breath_end(int start, int calc2) { return start + std::max(calc2, 1); }

// One run of a breath's do (srvdofunc 95, FUN_005cc4e0) at `frame`: the cast's first (its mode's action) and each
// re-run it queued.
struct BreathStep {
    bool flame = false;              // a flame made (FUN_0059fa30)
    int next = -1;                   // the frame of its next run, -1 none: the breath has ended
    int mode_end = -1;               // with it ended, the frame its mode ends (FUN_005cc3b0), else -1
};

// `made`: a flame made (FUN_0056d2c0 found the target's point and FUN_0059fa30 made it); `state_on`: state 0xc still on
// (FUN_00639df0); `inferno_len`: the monster's MonStats2 InfernoLen (+0x108).
// 0x5c8c10: its end: state 0xc off, the think InfernoLen frames on.
constexpr BreathStep breath_step(int frame, int end, int calc3, bool made, bool state_on, int inferno_len) {
    BreathStep step;
    step.flame = made;
    if (made && frame < end && state_on) step.next = frame + std::max(calc3, 1);
    else step.mode_end = frame + inferno_len;
    return step;
}

// The frame the breath's mode ends after a step, from the one it ended at before (kModeHeld none): a run that goes on
// clears the mode's end (FUN_00540e60 event 1, 0x5cc637); the end queues its own (FUN_005cc3b0 clears only event 0),
// so the earlier of the two.
inline constexpr int kModeHeld = 0x7fffffff;
constexpr int breath_mode_end(int mode_end, const BreathStep& step) { return step.next >= 0 ? kModeHeld : std::min(mode_end, step.mode_end); }

}  // namespace d2d::rules
