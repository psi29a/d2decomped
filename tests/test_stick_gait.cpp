// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// The stick's tilt with the run toggle on (apps/d2d/input/stick_gait.hpp).
#undef NDEBUG
#include "input/stick_gait.hpp"

#include <cassert>
#include <cstdio>
#include <exception>

using d2d::client::pad::StickGait;

int main() try {
    {   // the toggle on: a slight tilt walks from its first frame, a fuller one runs, and centred the toggle is back on
        StickGait gait;
        assert(gait.step(true, true, .3f, 1000) == false && gait.eased);
        assert(!gait.step(false, true, .6f, 1016));                    // between the two: as it was
        assert(gait.step(false, true, .8f, 1032) == true && !gait.eased);
        assert(!gait.step(true, true, .6f, 1048));
        assert(!gait.step(true, true, .3f, 1064) && gait.step(true, true, .3f, 1064 + 80) == false);
        assert(gait.step(false, false, 0.f, 1200) == true && !gait.eased);
    }
    {   // let go from a full tilt: the stick's way back through the middle isn't a walk
        StickGait gait;
        assert(!gait.step(true, true, 1.f, 1000));
        assert(!gait.step(true, true, .3f, 1016) && !gait.step(true, false, 0.f, 1032));
        assert(!gait.step(true, true, 1.f, 1048) && !gait.step(true, true, .3f, 1200));   // and the wait starts over
    }
    {   // the toggle off: always a walk
        StickGait gait;
        assert(!gait.step(false, true, .3f, 1000) && !gait.step(false, true, 1.f, 1016) && !gait.eased);
        assert(gait.toggle(false) == true && gait.toggle(true) == false);
    }
    {   // toggled off while the tilt walks: the hero walks on, however far the stick goes
        StickGait gait;
        assert(gait.step(true, true, .3f, 1000) == false);
        assert(!gait.toggle(false) && !gait.eased);
        assert(!gait.step(false, true, 1.f, 1016));
    }
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_stick_gait: %s\n", error.what());
    return 1;
}
