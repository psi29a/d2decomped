// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// The stick's tilt with the run toggle on (apps/d2d/input/stick_gait.hpp).
#undef NDEBUG
#include "input/stick_gait.hpp"

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <optional>

using d2d::client::pad::StickGait;

namespace {
constexpr std::optional<bool> kAsIs;
void expect([[maybe_unused]] std::optional<bool> got, [[maybe_unused]] std::optional<bool> want) { assert(got == want); }
}  // namespace

int main() try {
    {   // the toggle on: a slight tilt walks from its first frame, a fuller one runs, and centred the toggle is back on
        StickGait gait;
        expect(gait.step(true, true, .3f, 1000), false);
        assert(gait.eased);
        expect(gait.step(false, true, .6f, 1016), kAsIs);               // between the two: as it was
        expect(gait.step(false, true, .8f, 1032), true);
        assert(!gait.eased);
        expect(gait.step(true, true, .6f, 1048), kAsIs);
        expect(gait.step(true, true, .3f, 1064), kAsIs);
        expect(gait.step(true, true, .3f, 1064 + 80), false);
        expect(gait.step(false, false, 0.f, 1200), true);
        assert(!gait.eased);
    }
    {   // let go from a full tilt: the stick's way back through the middle isn't a walk
        StickGait gait;
        expect(gait.step(true, true, 1.f, 1000), kAsIs);
        expect(gait.step(true, true, .3f, 1016), kAsIs);
        expect(gait.step(true, false, 0.f, 1032), kAsIs);
        expect(gait.step(true, true, 1.f, 1048), kAsIs);
        expect(gait.step(true, true, .3f, 1200), kAsIs);                // and the wait starts over
    }
    {   // the toggle off: always a walk
        StickGait gait;
        expect(gait.step(false, true, .3f, 1000), kAsIs);
        expect(gait.step(false, true, 1.f, 1016), kAsIs);
        assert(!gait.eased);
        expect(gait.toggle(false), true);
        expect(gait.toggle(true), false);
    }
    {   // toggled off while the tilt walks: the hero walks on, however far the stick goes
        StickGait gait;
        expect(gait.step(true, true, .3f, 1000), false);
        expect(gait.toggle(false), kAsIs);
        assert(!gait.eased);
        expect(gait.step(false, true, 1.f, 1016), kAsIs);
    }
    {   // toggled off as the stick starts, the hero still running till the command gets there: no tilt or release runs again
        StickGait gait;
        expect(gait.toggle(true), false);
        expect(gait.step(true, true, .3f, 1000), kAsIs);
        assert(!gait.eased);
        expect(gait.step(true, true, .3f, 1016), kAsIs);
        expect(gait.step(false, true, .3f, 1040), kAsIs);
        expect(gait.step(false, false, 0.f, 1056), kAsIs);
        expect(gait.step(true, true, .3f, 1072), false);                // run on again some other way: the tilt counts
    }
    {   // toggled twice before the hero follows: on again; and one that never takes is given up
        StickGait gait;
        expect(gait.toggle(true), false);
        expect(gait.toggle(true), true);
        expect(gait.toggle(true), false);
        expect(gait.step(true, false, 0.f, 1000), kAsIs);
        expect(gait.step(true, true, .3f, 1000 + 500), false);
    }
    {   // the held Run key let go while the tilt walks: no tilt runs after that
        StickGait gait;
        expect(gait.step(true, true, .3f, 1000), false);
        gait.run_ended();
        expect(gait.step(false, true, 1.f, 1016), kAsIs);
        expect(gait.step(false, false, 0.f, 1032), kAsIs);
    }
    {   // the clock's first millisecond, 0: the waits start there, they aren't over
        StickGait gait;
        expect(gait.step(true, true, 1.f, 0), kAsIs);
        expect(gait.step(true, true, .3f, 0), kAsIs);
        expect(gait.toggle(true), false);
        expect(gait.step(true, true, .3f, 0), kAsIs);
        assert(gait.toggled);
    }
    {   // the clock wraps to 0 in the middle of a wait: 79 ms, then 80
        StickGait gait;
        constexpr std::uint32_t kStart = 0U - 79U;
        expect(gait.step(true, true, 1.f, kStart - 16), kAsIs);
        expect(gait.step(true, true, .3f, kStart), kAsIs);
        expect(gait.step(true, true, .3f, 0), kAsIs);
        expect(gait.step(true, true, .3f, 1), false);
    }
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_stick_gait: %s\n", error.what());
    return 1;
}
