// SPDX-License-Identifier: GPL-3.0-or-later
// What a menu's edit box is told (window.cpp) and holds (edit_field.hpp draws and drives it).
#pragma once

#include <edit_box.hpp>

#include <cstdint>

namespace d2d::client {

// What the keyboard did this frame, in its order: a letter, a key or a command, Enter.
struct EditInput {
    enum class Kind { letter, key, command, enter };
    Kind kind = Kind::letter;
    char16_t unit = 0;
    d2d::rules::EditKey key = d2d::rules::EditKey::other;
    d2d::rules::EditCommand command = d2d::rules::EditCommand::all;
    bool shift = false;
};

struct EditField {
    d2d::rules::EditBox box;
    std::uint32_t stepped_ms = 0;                        // the last step of a held mouse: game.exe's menus draw a frame every 40 ms
};

}  // namespace d2d::client
