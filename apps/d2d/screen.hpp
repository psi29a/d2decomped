// SPDX-License-Identifier: GPL-3.0-or-later
// The in-game screen's size, which the HUD and panels are laid out on, and the frame's height.
#pragma once

#include <screen_size.hpp>

namespace d2d::client {

// game.exe's DAT_0071146c by DAT_00711470 (FUN_0044ba20): 800x600, or 640x480 for Video Options'
// Resolution. The menus are kScreenWidth by kScreenHeight whatever it says.
inline d2d::rules::ScreenSize g_ui_screen;
[[nodiscard]] inline int ui_width() { return g_ui_screen.width; }
[[nodiscard]] inline int ui_height() { return g_ui_screen.height; }

// Where the camera point (the player's feet) lands in y: the camera sits at player - H/2 + 16
// (FUN_0045b440) and units are drawn 8 below it (FUN_0045afd0), so H/2 - 8. Floors centre on the
// view less the 40-pixel panel instead (FUN_0045aea0 -> FUN_00476000, read in FUN_0044c990), H/2 - 20
// for the camera's cell corner.
[[nodiscard]] inline int camera_screen_y() { return ui_height() / 2 - 8; }
[[nodiscard]] inline int floor_camera_y() { return (ui_height() - 40) / 2; }

}  // namespace d2d::client
