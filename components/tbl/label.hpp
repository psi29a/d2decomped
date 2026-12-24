// SPDX-License-Identifier: GPL-3.0-or-later
// A player's name on something of theirs ("Bob's Sword"), in the word order of the install's language, and the font
// their name takes in a box.
#pragma once

#include <string>
#include <string_view>

namespace d2d::tbl {

// FUN_005272b0: `thing` with its owner's name, by the language id (language.hpp).
[[nodiscard]] auto owner_label(std::string_view owner, std::string_view thing, int language) -> std::string;

// The panels' font for a player's name by its length in characters (0x49a5b3, 0x4a7cf0).
enum class NameFont { font16, font8, font6 };
[[nodiscard]] auto name_font(std::string_view name) -> NameFont;

}  // namespace d2d::tbl
