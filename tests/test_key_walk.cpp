// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// d2d's WASD walk (apps/d2d/input/key_walk.hpp, deviations.md improvement
// 25): game.exe has no keyboard walk, so this checks d2d's own rule. Held
// keys give a unit screen direction for ClientSession::pad_walk; the toggle
// off or a panel, menu or text box up gives none, and only the four walk
// keys are kept from the key config while the toggle is on.
#include "input/key_walk.hpp"

#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::client;

namespace {

// Whether `step` walks towards (want_x, want_y).
bool walks(const key_walk::Step& step, float want_x, float want_y) {
    return step.active && std::abs(step.x - want_x) < 1e-5f && std::abs(step.y - want_y) < 1e-5f;
}

}  // namespace

// The direction table, the cancels, the gates and the keys taken; 0 when all hold.
int main() try {
    constexpr float kDiag = 0.70710678f;
    const auto held = [](bool upward, bool left, bool downward, bool right) { return key_walk::Held{ upward, left, downward, right }; };
    // One key: straight, screen up is y < 0.
    assert(walks(key_walk::direction(true, true, held(true, false, false, false)), 0.f, -1.f));
    assert(walks(key_walk::direction(true, true, held(false, true, false, false)), -1.f, 0.f));
    assert(walks(key_walk::direction(true, true, held(false, false, true, false)), 0.f, 1.f));
    assert(walks(key_walk::direction(true, true, held(false, false, false, true)), 1.f, 0.f));
    // Two neighbours: a diagonal, unit length.
    assert(walks(key_walk::direction(true, true, held(true, false, false, true)), kDiag, -kDiag));
    assert(walks(key_walk::direction(true, true, held(true, true, false, false)), -kDiag, -kDiag));
    assert(walks(key_walk::direction(true, true, held(false, false, true, true)), kDiag, kDiag));
    assert(walks(key_walk::direction(true, true, held(false, true, true, false)), -kDiag, kDiag));
    // Opposite keys cancel; a third key walks its own way.
    assert(!key_walk::direction(true, true, held(true, false, true, false)).active);
    assert(!key_walk::direction(true, true, held(false, true, false, true)).active);
    assert(!key_walk::direction(true, true, held(true, true, true, true)).active);
    assert(walks(key_walk::direction(true, true, held(true, true, false, true)), 0.f, -1.f));
    assert(!key_walk::direction(true, true, held(false, false, false, false)).active);
    // The toggle off, or a panel / menu / chat / text box up: no walk.
    assert(!key_walk::direction(false, true, held(true, false, false, false)).active);
    assert(!key_walk::direction(true, false, held(true, false, false, true)).active);
    // The keys it takes from the key config: only W, A, S, D and only while it's on.
    constexpr std::uint16_t kWalkKeys[] = { 'W', 'A', 'S', 'D' };
    constexpr std::uint16_t kOtherKeys[] = { 'C', 'Q', 'R', 'E', 'w' };
    for (const std::uint16_t key : kWalkKeys) {
        assert(key_walk::takes(true, key));
        assert(!key_walk::takes(false, key));
    }
    for (const std::uint16_t key : kOtherKeys) assert(!key_walk::takes(true, key));
    assert(!key_walk::takes(true, 0x1b));   // Esc stays Esc
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_key_walk: %s\n", error.what());
    return 1;
}
