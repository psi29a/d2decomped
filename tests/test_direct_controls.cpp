// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// UX decisions; original aura selection uses SelectSkill, not an attack.
#include "input/gamepad_map.hpp"
#include "items/item_use.hpp"
#include "skills/pad.hpp"

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>

/**
 * Exercise controller focus ownership, assignment filtering, LT chord release orders and
 * panel/field input handoff, plus the shared item-use availability rules.
 */
int main() try {
    using namespace d2d::client;
    assert(pad::roster_target(true, 2, 1) == 1);
    assert(pad::roster_target(false, 2, 1) == 2);
    assert(pad::roster_target(false, -1, 1) == 1);
    assert(!skillpad::assignable_name("Kick"));
    assert(!skillpad::assignable_name("Scroll of Identify"));
    assert(!skillpad::assignable_name("Book of Identify"));
    assert(skillpad::assignable_name("Dragon Talon"));
    assert(skillpad::assignable_name("Book of Townportal"));
    const pad::Config config;
    for (bool release_modifier_first : { false, true }) {
        pad::Mapper mapper{ config };
        pad::Sample sample;
        sample.left_trigger = 1;
        (void)mapper.step(sample, pad::Context::Game, .01f);
        sample.held[std::size_t(pad::Button::South)] = true;
        assert(mapper.step(sample, pad::Context::Game, .01f).skill_slot == 0);
        if (release_modifier_first) sample.left_trigger = 0;
        else sample.held[std::size_t(pad::Button::South)] = false;
        assert(!mapper.step(sample, pad::Context::Game, .01f).swap_press);
        assert(!mapper.step({}, pad::Context::Game, .01f).swap_press);
    }
    pad::Mapper mapper{ config };
    pad::Sample south;
    south.held[std::size_t(pad::Button::South)] = true;
    (void)mapper.step(south, pad::Context::Game, .01f);
    pad::Sample both = south; both.left_trigger = 1;
    (void)mapper.step(both, pad::Context::Game, .01f);
    assert(!mapper.step(south, pad::Context::Game, .01f).swap_press);
    (void)mapper.step({}, pad::Context::Game, .01f);
    pad::Sample east; east.held[std::size_t(pad::Button::East)] = true;
    const auto close = mapper.step(east, pad::Context::Panel, .01f);
    assert(!close.rclick_press && close.keys.size() == 1 && close.keys[0] == pad::Key::Escape);
    (void)mapper.step(south, pad::Context::Panel, .01f, pad::SkillUi::Wheel);
    assert(mapper.step(south, pad::Context::Game, .01f).skill_slot == -1);
    (void)mapper.step({}, pad::Context::Game, .01f);
    assert(mapper.step(south, pad::Context::Game, .01f).skill_slot == 0);
    const skillpad::Sheet fresh;
    assert(fresh.slot(false, 0) == skillpad::kEmpty);
    const auto old = skillpad::read("main 36\ns0 -1\n");
    assert(old.trigger(true) == 36 && old.slot(false, 0) == skillpad::kEmpty);
    assert(skillpad::read(skillpad::write(old)) == old);
    assert(item_use_action("ibk", 0, false, false, false, true).kind == ItemUseKind::None);
    assert(item_use_action("ibk", 1, false, false, false, true).kind == ItemUseKind::Identify);
    assert(item_use_action("tbk", 1, false, true, false, true).kind == ItemUseKind::None);
    assert(item_use_action("tbk", 1, false, false, false, true).label == "Open portal");
    for (const auto* quest_item : { "ass", "tr2", "xyz" }) assert(item_use_action(quest_item, 0, false, true, false, false).kind != ItemUseKind::None);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_direct_controls: %s\n", error.what());
    return 1;
}
