// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <array>

namespace d2d::rules {

// The in-game screen game.exe lays its HUD and panels out on: DAT_0071146c by DAT_00711470, and the
// resolution flag DAT_007a5218 (0 at 640x480, 1 at 800x600) that picks inventory.txt's and belts.txt's rows.
struct ScreenSize {
    int width = 800;
    int height = 600;
    bool large = true;
    friend constexpr bool operator==(const ScreenSize&, const ScreenSize&) = default;
};

// The renderer's resolution index for the registry's Resolution (FUN_0047f1d0, 0x47f1f4..0x47f201):
// 0 for a stored 0, 2 for anything else (a missing value reads as 1).
[[nodiscard]] constexpr int resolution_index(int stored) { return stored == 0 ? 0 : 2; }

// The size FUN_0044ba20 sets for an index: 0 is 640x480, 2 is 800x600; any other index keeps `was`.
[[nodiscard]] constexpr ScreenSize screen_for_resolution(int index, ScreenSize was) {
    if (index == 0) return { 640, 480, false };
    if (index == 2) return { 800, 600, true };
    return was;
}

// d2d_panel_draw_order's panel offset (DAT_007a2858, -DAT_007a285c): game.exe lays its panels out on 640x480
// and centres them on 800x600, (0x50, 0x3c) there; none at 640x480.
[[nodiscard]] constexpr std::array<int, 2> panel_offset(const ScreenSize& screen) {
    return screen.large ? std::array<int, 2>{ 0x50, 0x3c } : std::array<int, 2>{ 0, 0 };
}

// The control panel's cels (FUN_004983d0), each by its bottom on the screen's foot: 800ctrlpnl7's six at
// 800x600, Panel\CtrlPnl7's five at 640x480 (0x4983fe).
struct ControlPanelCels {
    int count = 0;
    std::array<int, 6> x{};
};
[[nodiscard]] constexpr ControlPanelCels control_panel_cels(const ScreenSize& screen) {
    const int half = screen.width / 2;
    if (screen.large) return { 6, { 0, half - 0xeb, half - 0x6b, half + 0x15, half + 0x95, screen.width - 0x75 } };
    return { 5, { 0, half - 0x9b, half - 0x1b, half + 0x65, screen.width - 0x75, 0 } };
}

}  // namespace d2d::rules
