// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// The controller hold (apps/d2d/input/hold_confirm.hpp). It does not run ClientSession.
#include "input/hold_confirm.hpp"

#include <cassert>
#include <cstdio>
#include <exception>

using d2d::client::hold_confirm::Hold;
using d2d::client::hold_confirm::Step;

int main() try {
    Hold hold;
    hold.delay = 0.40f;
    assert(hold.step(true, true, true, 7, 1, 0.f) == Step::Pending);
    assert(hold.step(false, true, true, 7, 1, 0.20f) == Step::Pending);
    assert(hold.step(false, false, true, 7, 1, 0.f) == Step::Click);

    assert(hold.step(true, true, true, 7, 1, 0.f) == Step::Pending);
    assert(hold.step(false, true, true, 7, 1, 0.40f) == Step::Act);
    assert(hold.step(false, true, true, 7, 1, 0.10f) == Step::Idle);
    assert(hold.step(false, false, true, 7, 1, 0.f) == Step::Idle);

    assert(hold.step(true, true, true, 7, 1, 0.f) == Step::Pending);
    assert(hold.step(false, true, true, 8, 1, 0.10f) == Step::Idle);
    assert(hold.step(false, false, true, 8, 1, 0.f) == Step::Idle);

    assert(hold.step(true, true, true, 7, 1, 0.f) == Step::Pending);
    assert(hold.step(false, true, true, 7, 2, 0.10f) == Step::Idle);
    assert(hold.step(false, false, true, 7, 2, 0.f) == Step::Idle);

    assert(hold.step(false, true, true, 7, 1, 0.50f) == Step::Idle);
    assert(hold.step(false, false, true, 7, 1, 0.f) == Step::Idle);

    assert(hold.step(true, true, false, 7, 1, 0.f) == Step::Idle);

    // Pressed twice instead of held: one press is a click once no second came, however long it's held.
    Hold twice;
    twice.twice = true;
    assert(twice.step(true, true, true, 7, 1, 0.f) == Step::Pending);
    assert(twice.step(false, false, true, 7, 1, 0.20f) == Step::Pending);
    assert(twice.step(false, false, true, 7, 1, 0.20f) == Step::Click);
    assert(twice.step(false, false, true, 7, 1, 0.20f) == Step::Idle);
    assert(twice.step(true, true, true, 7, 1, 0.f) == Step::Pending);
    assert(twice.step(false, false, true, 7, 1, 0.10f) == Step::Pending);
    assert(twice.step(true, true, true, 7, 1, 0.f) == Step::Act);
    assert(twice.step(false, true, true, 7, 1, 0.50f) == Step::Idle);
    assert(twice.step(false, false, true, 7, 1, 0.f) == Step::Idle);
    // Another item in between: its own first press, and the one before does nothing.
    assert(twice.step(true, true, true, 7, 1, 0.f) == Step::Pending);
    assert(twice.step(true, true, true, 8, 1, 0.10f) == Step::Pending);
    assert(twice.step(false, false, true, 9, 1, 0.10f) == Step::Idle);
    assert(twice.twice && twice.step(true, true, false, 9, 1, 0.f) == Step::Idle);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_hold_confirm: %s\n", error.what());
    return 1;
}
