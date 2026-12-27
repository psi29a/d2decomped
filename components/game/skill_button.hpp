// SPDX-License-Identifier: GPL-3.0-or-later
// What the control panel's two skill buttons show, as game.exe picks it: the icon's colour and Throw's count.
// docs/research/re/skill-button-cell-draw.md.
#pragma once

#include <d2s_items.hpp>

#include <vector>

namespace d2d::game {

struct GameData;

// The icon's draw colour, game.exe's text colour numbers.
enum class IconColour { kPlain = 0, kRed = 1, kGold = 4 };

// A button's colour from its skill's status (Fight::skill_status); `barred` in a town, on a skill without InTown.
[[nodiscard]] constexpr IconColour skill_button_colour(int status, bool barred) {
    if (barred) return IconColour::kRed;
    if (status == 0) return IconColour::kPlain;
    return status == 6 ? IconColour::kGold : IconColour::kRed;
}

// The number on Throw's (skill 2) or Left Hand Throw's (4) button: the stack it throws from. 0: none drawn.
[[nodiscard]] int throw_count(const GameData& game_data, const std::vector<d2d::d2s::Item>& items, int skill);

}  // namespace d2d::game
