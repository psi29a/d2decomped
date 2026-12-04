// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// d2d.cfg's always_run (apps/d2d/input/always_run.hpp), game.exe's "Always
// Run": FUN_0047e750 writes the run toggle (0x7a0660) at a game's end and
// FUN_0047e720 sets it from the value at the next game's start, 0 when
// there's none. Run's held key has its own flag (0x7a065c, 0x44be60) and
// isn't kept.
#include "input/always_run.hpp"

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::client;

int main() try {
    assert(!always_run::runs(""));                                   // no value yet: a walk
    assert(always_run::runs(always_run::saved(true, false)));         // the toggle on: the next game runs
    assert(!always_run::runs(always_run::saved(false, false)));
    assert(!always_run::runs(always_run::saved(true, true)));         // only Run's key held: the toggle's off
    assert(always_run::runs("2"));                                    // any nonzero (FUN_00414f10: strtoul, base 0)
    assert(always_run::runs("0x1"));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_always_run: %s\n", error.what());
    return 1;
}
