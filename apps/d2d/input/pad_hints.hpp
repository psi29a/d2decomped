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

enum class Hint { None, Field, Bag, Stash, Shop, RepairShop, Skills, Buttons, Chat, Count };

inline constexpr std::uint32_t kHintMs = 9000;                    // long enough to read, then it's been shown

[[nodiscard]] constexpr bool seen(int shown, Hint hint) { return hint == Hint::None || (shown & (1 << int(hint))) != 0; }
[[nodiscard]] constexpr int see(int shown, Hint hint) { return shown | (1 << int(hint)); }

[[nodiscard]] inline std::string hint_text(const Bindings& bindings, Hint hint) {
    switch (hint) {
        case Hint::Field: return "Hold " + glyph(Button::LeftTrigger) + " for a second set of skills"
                               + (glyph(bindings, Action::SkillPicker) == "-" ? "" : "    Hold " + glyph(bindings, Action::SkillPicker) + " to assign them");
        case Hint::Buttons: return glyph(Button::Start) + " opens your last screen, held the game menu"
                                 + (glyph(bindings, Action::FieldAutomap) == "-" ? "" : "    " + glyph(bindings, Action::FieldAutomap) + " shows the map");
        case Hint::Chat: return "Hold " + glyph(Button::LeftTrigger) + " and press " + glyph(Button::LeftStick) + " to chat";
        case Hint::Bag: return glyph(bindings, Action::TabPrev) + " " + glyph(bindings, Action::TabNext) + " change screens    " + tilt_glyph(Button::LeftStick) + " still walks";
        case Hint::Stash: return glyph(bindings, Action::DropItem) + " moves an item across    " + glyph(Button::LeftTrigger) + " jumps to the other side";
        case Hint::Shop: return "Mark items with " + glyph(bindings, Action::Trade) + ", then hold " + glyph(Button::South) + " to sell them all";
        case Hint::RepairShop: return glyph(Button::LeftStick) + " repairs the item you point at    Hold it to repair everything";
        case Hint::Skills: return "Pick a skill, then press the button to put it on    Hold " + glyph(Button::LeftTrigger) + " for the second set";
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
