// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <array>
#include <string_view>
#include <utility>

namespace d2d::rules {

// The loading screen's DC6 (FUN_00456550, 0x6d6528 / 0x6d6544): DATA\GLOBAL's "UI\Loading\Loadingscreen"
// for ENG (language id 0, FUN_00525150), DATA\LOCAL's "UI\LoadingScreen" for any other.
[[nodiscard]] constexpr std::string_view loading_screen_path(int language) {
    return language == 0 ? R"(data\global\ui\Loading\Loadingscreen.dc6)" : R"(data\local\ui\LoadingScreen.dc6)";
}

// Its palette (FUN_00454740, 0x6d64cc, from FUN_00456550 before the DC6): DATA\GLOBAL's
// "Palette\Loading\pal.dat", whatever the language; the act's comes back when it ends (FUN_004547b0).
inline constexpr std::string_view kLoadingPalettePath = R"(data\global\palette\Loading\pal.dat)";

// Where FUN_004565e0 draws its frame (0x45678e..0x4567ca): x screen_w / 2 - 0x80, the bottom screen_h / 2 + 0x80.
// {left, bottom}.
[[nodiscard]] constexpr std::array<int, 2> loading_screen_spot(int screen_w, int screen_h) {
    return { screen_w / 2 - 0x80, screen_h / 2 + 0x80 };
}

// An act change's load (S->C 0x05 to 0x04): one frame of the loading screen, and no game frame (FUN_0044efa0
// skips FUN_00481600 while 0x7a061c is clear), so the next input stage sends nothing. The two are taken
// apart: the draw may come before the next input stage.
struct ActLoad {
    bool draw = false;
    bool hold_input = false;
    constexpr void changed() { draw = hold_input = true; }
    [[nodiscard]] constexpr bool take_draw() { return std::exchange(draw, false); }
    [[nodiscard]] constexpr bool take_input() { return std::exchange(hold_input, false); }
};

}  // namespace d2d::rules
