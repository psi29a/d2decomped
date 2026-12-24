// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <cstdint>

namespace d2d::rules {

// Charge's run: FUN_005cf8c0's 7 for its sequence (4: row 0's byte +5). A lap of the run is 7 frames, the attack's do starts the sequence at row 7, and
// the run's reach at row 8.
// 0x4c9d70: the frames of the run, from the sequence's first row.
inline constexpr int kChargeRunFrames = 7;

// What Charge's do (srvdofunc 67, FUN_005cf900) sees as it runs.
struct ChargeSeen {
    bool monster = false;            // the charger is a monster (unit type 1)
    bool running = false;            // its skill node's flag 1
    bool path_ended = false;         // the node's flag 2 (FUN_00580460: the path step's FUN_00554ca0 gave 2)
    bool target_found = false;       // the node's target (FUN_00552f60)
    bool target_in_reach = false;    // FUN_00622c40(charger, target, reach_extra); in the attack also alive (FUN_005541b0)
    int since = 0;                   // game frames since the lap began (frame - unit +0x44 >> 8)
    bool pick_found = false;         // FUN_0056bd10's unit within 3
    bool pick_in_reach = false;      // FUN_00622c40(charger, pick, ...)
};

enum class ChargeStrike : std::uint8_t { kNone, kTarget, kPick };

// What it does.
struct ChargeDo {
    bool running = false;            // the node's flag 1 after
    int row = -1;                    // the row the sequence jumps to (FUN_00553dc0), -1 none
    bool do_next_frame = false;      // a do event a frame on
    bool end_next_frame = false;     // the mode ends a frame on (else at the sequence's end)
    bool stop = false;               // the move stops (FUN_00571b70)
    ChargeStrike strike = ChargeStrike::kNone;
    bool take_pick = false;          // the pick becomes the node's target
    bool clear_target = false;       // the node's target cleared
    bool no_more_do = false;         // unit +0xc4 bit 0x40: FUN_00580460 calls no more do
    bool done = true;                // its return; false: the skill ends
    int reach_extra = 0;             // the extra its last FUN_00622c40 took
};

// FUN_005cf900. Running (flag 1):
// - the target in reach (0x5cf9c5): flags 0, the move stops, the sequence on to row 8, whose jump queues the
//   attack's do a frame on;
// - the path going on (0x5cface): every do event cleared and one queued a frame on (0x5cfaf4), bit 0x40 cleared;
//   after 7 frames since the lap began, row 0 again (flags 1). So the run never plays the attack's rows;
// - the path ended (0x5cfa01): flags 0, the move stops; a pick within 3 in reach is the target (0x5cfa4d), else
//   the end a frame on (0x5cfa9d). The run cleared the do events, so neither strikes: with the pick the sequence
//   plays on to its end.
// The attack (flags 0, 0x5cfb2f): bit 0x40, the target cleared, row 7; the target, or with none a pick within 3
// from any id (0x5cfb7f); none, the end a frame on. FUN_00622c40 (extra 3 for a monster charger) and alive
// (FUN_005541b0) gate the strike.
constexpr ChargeDo charge_do(const ChargeSeen& seen) {
    ChargeDo out;
    if (seen.running) {
        if (seen.target_found) out.reach_extra = seen.monster && seen.path_ended ? 3 : 0;
        if (seen.target_found && seen.target_in_reach) {
            out.row = kChargeRunFrames + 1;
            out.do_next_frame = true;
            out.stop = true;
            return out;
        }
        if (!seen.path_ended) {
            out.running = true;
            out.do_next_frame = true;
            if (seen.since >= kChargeRunFrames) out.row = 0;
            return out;
        }
        out.stop = true;
        if (seen.pick_found) out.reach_extra = 0;
        if (seen.pick_found && seen.pick_in_reach) {
            out.take_pick = true;
            return out;
        }
        out.end_next_frame = true;
        out.done = false;
        return out;
    }
    out.stop = true;
    out.row = kChargeRunFrames;
    out.clear_target = true;
    out.no_more_do = true;
    if (!seen.target_found && !seen.pick_found) {
        out.end_next_frame = true;
        out.done = false;
        return out;
    }
    out.reach_extra = seen.monster ? 3 : 0;
    if (seen.target_found ? seen.target_in_reach : seen.pick_in_reach) out.strike = seen.target_found ? ChargeStrike::kTarget : ChargeStrike::kPick;
    return out;
}

}  // namespace d2d::rules
