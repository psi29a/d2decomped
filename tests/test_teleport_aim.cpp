// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-sources: apps/d2d/input/teleport_aim.cpp
// test-includes: apps/d2d
#include "input/teleport_aim.hpp"
#include "input/touch/gestures.hpp"
#include "input/touch/input.hpp"

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

int main() try {
    using namespace d2d::client;
    const auto half = teleport_stick_drag(1.f, 0.f, .5f);
    const auto full = teleport_stick_drag(1.f, 0.f, 1.f);
    assert(half.first * 2.f == full.first && half.second == 0 && full.second == 0);
    assert(teleport_stick_drag(1.f, 0.f, 2.f) == full);
    assert(teleport_stick_drag(1.f, 0.f, -1.f).first == 0);
    TeleportAim aim;
    aim.preview = touch::Target{ 54, -1, 5.f, 6.f, false, true };
    assert(!aim.matches(aim.preview));
    aim.display();
    assert(aim.matches(aim.preview));
    auto changed = aim.preview;
    changed.x += .2f;
    assert(!aim.matches(changed));
    changed = aim.preview; changed.valid = false;
    assert(!aim.matches(changed));
    changed = aim.preview; changed.skill = 42;
    assert(!aim.matches(changed));
    // A ground spell: a tap is let go early and never moves; a hold is moved by the stick and stays put when it springs back.
    {
        const auto expect = []([[maybe_unused]] Placing got, [[maybe_unused]] Placing want) { assert(got == want); };
        TeleportAim spell;
        spell.button = 1;
        spell.ground = true;
        spell.dx = 50.f;
        spell.pressed_ms = spell.moved_ms = 1000;
        expect(spell.place(true, 1100, 1.f, 0.f), Placing::Waiting);
        assert(!spell.manual && !spell.placing(1100));
        expect(spell.place(false, 1150, 0.f, 0.f), Placing::Tapped);
        expect(spell.place(true, 1250, 0.f, 0.f), Placing::Held);
        assert(!spell.manual && spell.dx == 50.f && spell.placing(1250));
        expect(spell.place(true, 1300, 1.f, 0.f), Placing::Held);
        assert(spell.manual && spell.dx > 60.f && spell.dy == 0.f);
        const float kept = spell.dx;
        expect(spell.place(true, 1400, 0.f, 0.f), Placing::Held);
        assert(spell.dx == kept);
        for (std::uint32_t at_ms = 1500; at_ms < 5000; at_ms += 100) expect(spell.place(true, at_ms, 1.f, 1.f), Placing::Held);
        assert(spell.dx == touch::kSkillAimX / 2 && spell.dy == touch::kSkillAimDown / 2);   // never off the screen
        expect(spell.place(false, 5000, 0.f, 0.f), Placing::Cast);
        spell.clear();
        assert(!spell.ground && !spell.placing(9000));
    }
    aim.clear();
    assert(!aim.matches(changed) && aim.button == -1 && !aim.shown);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_teleport_aim: %s\n", error.what());
    return 1;
}
