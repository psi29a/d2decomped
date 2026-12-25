// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "input/gamepad_map.hpp"
#include "skills/pad.hpp"

#include <cstddef>
#include <utility>

namespace d2d::client::skillpad {

// Config::held_skills: a press starts a skill going as if its button were held, the next press of it stops it,
// and another skill's press takes over. `repeats(button, alternate)`: whether that button's skill is one to keep up.
struct Going {
    int button = -1;                               // 0..5, kSlots for RT, -1 nothing
    int quiet = -1;                                // the button that stopped it, still down
    template <class Repeats>
    void step(pad::Actions& actions, Repeats&& repeats) {
        const int pressed = actions.main_skill ? kSlots : actions.skill_slot;
        const auto down = [&](int which) -> bool& { return which == kSlots ? actions.main_skill_down : actions.slot_down[std::size_t(which)]; };
        if (pressed >= 0 && pressed == button) {
            quiet = std::exchange(button, -1);
            if (pressed == kSlots) actions.main_skill = false;
            else actions.skill_slot = -1;
        } else if (pressed >= 0) {
            quiet = -1;
            button = repeats(pressed, actions.modifier_held) ? pressed : -1;
        }
        if (quiet >= 0) {
            if (bool& still = down(quiet); still) still = false;
            else quiet = -1;
        }
        if (button >= 0) down(button) = true;
    }
};

// Interact can open a modal during this sequence: recheck the owning pad before each destination.
template <class Eligible, class Blocked, class Perform>
void dispatch_buttons(const pad::Actions& actions, const Sheet& sheet, HoldSet& slots, TriggerHold& trigger,
                      int right_skill, Eligible&& eligible, Blocked&& blocked, Perform&& perform) {
    if (blocked()) return;
    const int trigger_set = trigger.set_for(actions.main_skill, actions.main_skill_down, actions.modifier_held);
    if (trigger_set >= 0) {
        int skill = sheet.trigger(trigger_set == 1);
        if (skill == kUnset) skill = right_skill;
        perform(eligible(skill) ? skill : kEmpty, actions.main_skill, actions.main_skill_down, kSlots);
    }
    for (int index = 0; index < kSlots; ++index) {
        if (blocked()) return;
        const bool press = actions.skill_slot == index;
        const bool button_down = actions.slot_down[std::size_t(index)];
        const int set = slots.set_for(index, press, button_down, actions.modifier_held);
        if (set >= 0) perform(sheet.slot(set == 1, index), press, button_down, index);
    }
}

} // namespace d2d::client::skillpad
