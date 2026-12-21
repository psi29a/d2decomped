// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

namespace d2d::rules {

// The in-game screen game.exe lays its HUD and panels out on: DAT_0071146c by DAT_00711470.
struct ScreenSize {
    int width = 800;
    int height = 600;
    friend constexpr bool operator==(const ScreenSize&, const ScreenSize&) = default;
};

// The renderer's resolution index for the registry's Resolution (FUN_0047f1d0, 0x47f1f4..0x47f201):
// 0 for a stored 0, 2 for anything else (a missing value reads as 1).
[[nodiscard]] constexpr int resolution_index(int stored) { return stored == 0 ? 0 : 2; }

// The size FUN_0044ba20 sets for an index: 0 is 640x480, 2 is 800x600; any other index keeps `was`.
[[nodiscard]] constexpr ScreenSize screen_for_resolution(int index, ScreenSize was) {
    if (index == 0) return { 640, 480 };
    if (index == 2) return { 800, 600 };
    return was;
}

}  // namespace d2d::rules
