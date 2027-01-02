// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/touch/fade.cpp apps/d2d/input/touch/flick.cpp apps/d2d/input/touch/settings.cpp
// The touch settings' file, and how the controls fade.
#include "input/touch/fade.hpp"
#include "input/touch/flick.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/settings.hpp"

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

int main() try {
    using namespace d2d::client::touch;
    Settings kept;
    kept.lesson.way = SecondSkills::Flick;
    kept.lesson.good = 12;
    kept.lesson.undo_fights = 1;
    kept.refill = kept.names = false;
    kept.moved[kMana] = { -12.5f, 30.f };
    kept.stick_moved = { 8.f, -4.f };
    kept.sized[kLife] = 3;
    kept.extra = 0b1010U;
    kept.moved[kSkillFirst + 5] = { 3.f, 4.f };
    const auto read = read_settings(write_settings(kept));
    assert(read.lesson.way == SecondSkills::Flick && read.lesson.good == 12 && read.lesson.undo_fights == 1);
    assert(!read.refill && !read.names && read.moved[kMana].x == -12.5f && read.moved[kMana].y == 30.f && read.stick_moved.y == -4.f && read.sized[kLife] == 3 && read.sized[kMana] == 0);
    assert(read.extra == 0b1010U && read.moved[kSkillFirst + 5].x == 3.f && read.moved[kSkillFirst + 5].y == 4.f);
    // The numbers of a file from before buttons could be added: 4 was the attack button, 6 the mana globe.
    const auto older = read_settings("button 4 1 2\nsize 6 2\n");
    assert(older.extra == 0 && older.moved[kAttackButton].y == 2.f && older.sized[kMana] == 2);
    // A file someone broke leaves the defaults, and nothing out of range.
    const auto broken = read_settings("second_skills 9\nflicks -4\nbutton 99 1 1\nextra 99\nbutton 6 1\nbutton 7 1e30 nan\nstick x\nsize 5 90\nsize 99 1\nnonsense\n\n");
    assert(broken.lesson.way == SecondSkills::Both && broken.lesson.good == 0 && broken.refill && broken.names && broken.stick_moved.x == 0.f && broken.sized[kLife] == kLargest && broken.extra == 3U);
    for (const auto& offset : broken.moved) assert(offset.x == 0.f && offset.y == 0.f);

    Fades fades;
    const Moment fight{ .enemy_near = true }, quiet{}, town{ .town = true };
    fades.update(fight, 1000);
    assert(fades.level(Fading::Skills) == 1.f && fades.level(Fading::Menus) == 1.f);   // not rested yet
    std::uint32_t now = 1000;
    for (; now < 4900; now += 100) fades.update(quiet, now);
    assert(fades.level(Fading::Skills) == 1.f);
    for (; now < 7000; now += 100) fades.update(quiet, now);
    assert(fades.level(Fading::Skills) == kQuiet && fades.level(Fading::Stick) == 1.f);
    fades.update(fight, now);
    assert(fades.level(Fading::Skills) == 1.f && fades.level(Fading::Life) == 1.f);    // up at once
    // Low on life, the menus are nearly gone and the life globe is whole.
    assert(rest_level(Fading::Life, { .life = .2f }) == 1.f && rest_level(Fading::Menus, { .life = .2f }) < .2f);
    assert(rest_level(Fading::Skills, town) == kQuiet && rest_level(Fading::Menus, town) == 1.f);
    for (; now < 20000; now += 100) fades.update(town, now);
    assert(fades.level(Fading::Skills) == kQuiet);
    fades.wake(Fading::Skills, now);
    fades.update(town, now + 100);
    assert(fades.level(Fading::Skills) == 1.f);
    // A long gap between two frames: none of the wait counts as fading.
    Fades held;
    held.update(fight, 1000);
    held.update(quiet, 5000);
    assert(held.level(Fading::Skills) == 1.f);
    held.update(quiet, 5100);
    assert(held.level(Fading::Skills) < 1.f && held.level(Fading::Skills) > .85f);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_settings: %s\n", error.what());
    return 1;
}
