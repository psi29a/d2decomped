// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: font palette dc6 game picture
// test-includes: apps/d2d
// test-sources: apps/d2d/input/pad_glyph.cpp apps/d2d/render/canvas.cpp apps/d2d/render/draw_list.cpp
// A pad's first-use hints: each shows once, and names the buttons as they are bound.
#include "input/pad_hints.hpp"

#include "input/gamepad_map.hpp"
#include "input/pad_glyph.hpp"

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

int main() try {
    using namespace d2d::client::pad;
    HintTimer timer;
    int shown = 0;
    const auto expect_at = [&](Hint screen, std::uint32_t now_ms, [[maybe_unused]] Hint want) {
        const Hint done = timer.step(screen, shown, now_ms);
        if (done != Hint::None) shown = see(shown, done);
        assert(timer.showing == want);
    };
    // The field's shows, runs its time and doesn't come back.
    expect_at(Hint::Field, 100, Hint::Field);
    expect_at(Hint::Field, 5000, Hint::Field);
    expect_at(Hint::Field, 100 + kHintMs, Hint::None);
    assert(seen(shown, Hint::Field));
    expect_at(Hint::Field, 200 + kHintMs, Hint::None);
    // A bag closed at once shows it again; closed after a look, not.
    expect_at(Hint::Bag, 20000, Hint::Bag);
    expect_at(Hint::Field, 20300, Hint::None);
    assert(!seen(shown, Hint::Bag));
    expect_at(Hint::Bag, 21000, Hint::Bag);
    expect_at(Hint::None, 23000, Hint::None);
    assert(seen(shown, Hint::Bag));
    // One screen to the next.
    expect_at(Hint::Stash, 30000, Hint::Stash);
    expect_at(Hint::Shop, 32000, Hint::Shop);
    assert(seen(shown, Hint::Stash) && !seen(shown, Hint::Shop));
    // Every hint has words, with the buttons as bound.
    Bindings bindings;
    for (int hint = 1; hint < int(Hint::Count); ++hint) assert(!hint_text(bindings, Hint(hint)).empty());
    assert(plain(Family::Xbox, hint_text(bindings, Hint::Bag)).starts_with("LB RB change screens"));
    bindings[Action::TabPrev] = { Button::Back, Bindings::kNone };
    assert(plain(Family::PlayStation, hint_text(bindings, Hint::Bag)).starts_with("Share R1 change screens"));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pad_hints: %s\n", error.what());
    return 1;
}
