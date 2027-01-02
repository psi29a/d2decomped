// SPDX-License-Identifier: GPL-3.0-or-later
// Pictures the touch pages make of the game's own: a line of its letters, and its plus as a minus.
#pragma once

#include <dc6.hpp>
#include <font.hpp>
#include <palette.hpp>

#include <cstdint>
#include <string_view>

namespace d2d::client {

/**
 * The display's ramp the other way (Palette::ramp): the game's brightness goes over the whole picture as it's shown, and
 * the touch controls' own colours are to be seen as they're written. True: it has changed since the last frame.
 */
bool read_ramp();
[[nodiscard]] d2d::palette::Rgba unramped(d2d::palette::Rgba colour);
/** A number for the ramp read last. */
[[nodiscard]] std::uint64_t ramp_number();

/** How far a font's capitals stand below the middle of its line: the game's fonts keep their room at the top. */
[[nodiscard]] int ink_drop(const d2d::font::Font& font);

/** `text` as one picture, as high as the letters' own, which are higher than the line. */
[[nodiscard]] d2d::dc6::Frame letters_of(const d2d::font::Font& font, std::string_view text);

/** The game's plus button as a minus: the ground drawn over its cross, and a bar of the cross's own colours laid on that. */
[[nodiscard]] d2d::dc6::Frame minus_of(const d2d::dc6::Frame& plus, const d2d::palette::Palette& palette);

/** That minus pressed: moved and darkened as the game's `pressed` plus is from its `plus`, whose edge it keeps. */
[[nodiscard]] d2d::dc6::Frame pressed_minus(const d2d::dc6::Frame& plus, const d2d::dc6::Frame& pressed, const d2d::palette::Palette& palette);

}  // namespace d2d::client
