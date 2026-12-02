// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <array>
#include <string_view>

namespace d2d::rules {

// The loading screen's DC6 (FUN_00456550, 0x6d6528 / 0x6d6544): DATA\GLOBAL's "UI\Loading\Loadingscreen"
// for ENG (language id 0, FUN_00525150), DATA\LOCAL's "UI\LoadingScreen" for any other.
[[nodiscard]] constexpr std::string_view loading_screen_path(int language) {
    return language == 0 ? R"(data\global\ui\Loading\Loadingscreen.dc6)" : R"(data\local\ui\LoadingScreen.dc6)";
}

// Where FUN_004565e0 draws its frame (0x45678e..0x4567ca): x screen_w / 2 - 0x80, the bottom screen_h / 2 + 0x80.
// {left, bottom}.
[[nodiscard]] constexpr std::array<int, 2> loading_screen_spot(int screen_w, int screen_h) {
    return { screen_w / 2 - 0x80, screen_h / 2 + 0x80 };
}

}  // namespace d2d::rules
