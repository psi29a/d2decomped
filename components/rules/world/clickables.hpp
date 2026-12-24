// SPDX-License-Identifier: GPL-3.0-or-later
// Objects a click sets off that go on by themselves (OBJECTS\ObjMode.cpp,
// game.exe 1.14d): Act 4's trapped souls, Act 3's stashes and Act 5's evil
// urns. docs/research/re/objects.md "Trapped souls, stashes, evil urns".
#pragma once

#include "rules.hpp"

#include <cstdint>

namespace d2d::rules {

// What an object's handler asks for: the mode it goes to (-1: as it is) and
// in how many frames its events 1 (OP to ON) and 9 or 10 come (0: not queued).
struct ObjectStep {
    int mode = -1;
    int on_frames = 0;
    int next_frames = 0;
};

// A trapped soul operated in mode 0: `round` is a chest round (true: it
// dropped something), on the object seed's 90 in 100; else it burns.
template <class Round>
ObjectStep soul_opened(Rng& objects, int frames_op, Round&& round) {
    if (objects(100) < 90) return { .mode = round() ? 5 : -1 };
    return { .mode = 1, .on_frames = frames_op + 1, .next_frames = 20 };
}

// Its event 9. `burns` is its data's byte +4; `burn` its blast.
template <class Burn, class Round>
ObjectStep soul_event(int mode, std::uint8_t& burns, int frames_s1, Burn&& burn, Round&& round) {
    if (mode == 1) return { .next_frames = 10 };
    if (mode == 3) return { .mode = 4 };
    if (mode != 2) return {};
    if (++burns <= 1) {
        burn();
        return { .next_frames = 25 };
    }
    if (!round()) return {};
    return { .mode = 3, .next_frames = frames_s1 + 1 };
}

// An Act 3 stash operated in mode 0: its drop (event 10) waits for Parm1.
constexpr ObjectStep stash_opened(int frames_op, int parm1) {
    return { .mode = 1, .on_frames = frames_op + 1, .next_frames = parm1 + 1 };
}

// A floor spike trap's event 3 (FUN_005818b0): its state (object data +4) after it, a mode it goes to (-1 none) and
// the frames to the next. 0 waits for someone on it, 1 is sprung and strikes who's still there, 2 is out.
struct SpikeStep { int state = 0, mode = -1, next_frames = 15; };
SpikeStep spike_step(int state, int mode, bool touched, int frames_op);

// An evil urn that dropped something raises a pack: a step of the object seed
// % 255 not over objects.txt Parm7 (255: always).
bool urn_raises(Rng& objects, int parm7);

}  // namespace d2d::rules
