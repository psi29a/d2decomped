// SPDX-License-Identifier: GPL-3.0-or-later
// A pad's buttons drawn as icons, in the look of the pad in hand, and the
// prompts that carry them. A prompt is plain text in which glyph(button)
// stands for the icon: who writes it needn't know the pad or the size.
#pragma once

#include "input/gamepad_map.hpp"

#include <font.hpp>
#include <palette.hpp>

#include <array>
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::client::pad {

struct GlyphLine { float from_x = 0, from_y = 0, to_x = 0, to_y = 0; };   // in the icon's box, 0..1
struct ButtonShape {
    enum class Outline { Round, Shoulder, Trigger, Stick, Cross } outline = Outline::Round;
    std::string_view text;                       // the letters on it, "" when `lines` says it
    std::vector<GlyphLine> lines;
    std::array<std::uint8_t, 3> tint{ 199, 179, 119 };
};
[[nodiscard]] ButtonShape button_shape(Family family, Button button);

// The icon's place in a prompt; an unbound button is a dash. A stick's is its click: an arrow down onto a line beside it.
[[nodiscard]] std::string glyph(Button button);
// A stick to tilt, not click: an arrow out to each side.
[[nodiscard]] std::string tilt_glyph(Button stick);
// The same for a button to hold: a ring round it, which fills as the hold goes on.
[[nodiscard]] std::string hold_glyph(Button button);
// The button an action is on, first choice first, or Bindings::kNone.
[[nodiscard]] Button button_of(const Bindings& bindings, Action action);
[[nodiscard]] inline std::string glyph(const Bindings& bindings, Action action) { return glyph(button_of(bindings, action)); }
[[nodiscard]] inline std::string hold_glyph(const Bindings& bindings, Action action) { return hold_glyph(button_of(bindings, action)); }
// A prompt with each icon as its button's name: logs, devctl.
[[nodiscard]] std::string plain(Family family, std::string_view prompt);

struct PromptLook {
    const font::Font* font = nullptr;
    const palette::Palette* pal = nullptr;
    Family family = Family::Xbox;
    int size = 16;                               // an icon's height in pixels
    std::array<std::uint8_t, 3> tint{ 199, 179, 119 };
    int lift = 0;                                // how far the font's letters stand below their line's middle
    bool twice = false;                          // a hold is two presses (Config::holds)
};
// The hold going on: `done` 0..1 of `button`'s. The other hold icons show an empty ring.
struct HoldRing { Button button = Button::Count; float done = 0; };
struct Canvas { std::vector<std::uint8_t>& pixels; int width = 0, height = 0; };

[[nodiscard]] int button_width(const PromptLook& look, Button button, bool tilt = false);
// `lit`: pressed or held. `ring`: how much of a hold is done, 0..1; below 0 none.
void draw_button(const Canvas& canvas, const PromptLook& look, Button button, int left, int top, bool lit = false, float ring = -1.f, bool tilt = false);
[[nodiscard]] int measure_prompt(const PromptLook& look, std::string_view prompt);
// Centred on the row [top, top + look.size). Returns the right end.
int draw_prompt(const Canvas& canvas, const PromptLook& look, int left, int top, std::string_view prompt, const HoldRing& ring = {});

}  // namespace d2d::client::pad
