// SPDX-License-Identifier: GPL-3.0-or-later
// A pad's first-use hints: one line the first time a screen opens, for what
// its own prompts leave out. Shown once each; Configure Controls' row turns
// them off or shows them again.
#pragma once

#include "input/gamepad_map.hpp"
#include "input/pad_glyph.hpp"

#include <cstdint>
#include <string>

namespace d2d::client::pad {

enum class Hint { None, Field, Bag, Stash, Shop, RepairShop, Skills, Buttons, Chat, Lock, Count };

inline constexpr std::uint32_t kHintMs = 9000;                    // long enough to read, then it's been shown

[[nodiscard]] constexpr bool seen(int shown, Hint hint) { return hint == Hint::None || (shown & (1 << int(hint))) != 0; }
[[nodiscard]] constexpr int see(int shown, Hint hint) { return shown | (1 << int(hint)); }

[[nodiscard]] inline std::string hint_text(const Bindings& bindings, Hint hint) {
    switch (hint) {
        case Hint::Field: return hold_glyph(Button::LeftTrigger) + " second set of skills"
                               + (glyph(bindings, Action::SkillPicker) == "-" ? "" : "    " + hold_glyph(bindings, Action::SkillPicker) + " assign skills");
        case Hint::Buttons: return glyph(Button::Start) + " opens your last screen    " + hold_glyph(Button::Start) + " game menu"
                                 + (glyph(bindings, Action::FieldAutomap) == "-" ? "" : "    " + glyph(bindings, Action::FieldAutomap) + " shows the map");
        case Hint::Lock: return hold_glyph(bindings, Action::Interact) + " locks on to an enemy, or lets it go    " + tilt_glyph(Button::RightStick) + " flick for the next one";
        case Hint::Chat: return hold_glyph(Button::LeftTrigger) + " + " + glyph(Button::LeftStick) + " chat";
        case Hint::Bag: return glyph(bindings, Action::TabPrev) + " " + glyph(bindings, Action::TabNext) + " change screens    " + tilt_glyph(Button::LeftStick) + " still walks";
        case Hint::Stash: return glyph(bindings, Action::DropItem) + " moves an item across    " + glyph(Button::LeftTrigger) + " jumps to the other side";
        case Hint::Shop: return glyph(bindings, Action::Trade) + " marks items    " + hold_glyph(Button::South) + " sells all you marked";
        case Hint::RepairShop: return glyph(Button::LeftStick) + " repairs the item you're on    " + hold_glyph(Button::LeftStick) + " repairs everything";
        case Hint::Skills: return "Pick a skill, then press the button to put it on    " + hold_glyph(Button::LeftTrigger) + " second set";
        case Hint::None: case Hint::Count: break;
    }
    return {};
}

// The hint on screen: `now` is the screen's (None: a screen without one), `shown` the ones already seen. A hint is
// seen once its time is up or its screen closes after a second, so a screen passed by quickly shows it again.
struct HintTimer {
    Hint showing = Hint::None;
    std::uint32_t since_ms = 0;

    // The hint that has now been seen, None while there's nothing new.
    [[nodiscard]] Hint step(Hint now, int shown, std::uint32_t now_ms) {
        const std::uint32_t age = now_ms - since_ms;
        Hint done = Hint::None;
        if (showing != Hint::None && (showing != now ? age >= 1000 : age >= kHintMs)) done = showing;
        if (done != Hint::None) shown = see(shown, done);
        if (showing != now || done != Hint::None) {
            showing = seen(shown, now) ? Hint::None : now;
            since_ms = now_ms;
        }
        return done;
    }
};

}  // namespace d2d::client::pad
