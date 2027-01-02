// SPDX-License-Identifier: GPL-3.0-or-later
// What the player has set for touch, kept beside the characters: the second skills' way, the buttons' places.
#pragma once

#include "input/touch/flick.hpp"
#include "input/touch/layout.hpp"

#include <array>
#include <string>
#include <string_view>

namespace d2d::client::touch {

struct Settings {
    FlickLesson lesson;
    bool refill = true;               // the belt takes a potion from the bag after a drink
    bool names = true;                // what lies near says its name
    unsigned extra = 0;               // the skill buttons added: a bit each
    std::array<LayoutState::Offset, kButtonCount> moved{};
    LayoutState::Offset stick_moved{};
    std::array<int, kButtonCount> sized{};
};

/** One `name value...` a line; what isn't there or can't be read stays as it is by default. */
[[nodiscard]] std::string write_settings(const Settings& settings);
[[nodiscard]] Settings read_settings(std::string_view text);

} // namespace d2d::client::touch
