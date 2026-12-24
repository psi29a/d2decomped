// SPDX-License-Identifier: GPL-3.0-or-later
// The in-game screen's size, which the HUD and panels are laid out on, and the frame's height.
#pragma once

#include <screen_size.hpp>

namespace d2d::client {

// game.exe's DAT_0071146c by DAT_00711470 (FUN_0044ba20): 800x600, or 640x480 for Video Options'
// Resolution. The menus are kScreenWidth by kScreenHeight whatever it says.
inline d2d::rules::ScreenSize g_ui_screen;
// The setting a game's start and Video Options apply: d2d.cfg's resolution, game.exe's registry Resolution.
inline int g_resolution_setting = 1;
inline int g_npc_speech = 2;   // the Sound page's NPCSpeech row (rules::speech_option), d2d.cfg npc_speech
// Video Options changed it: the main loop takes it before the next frame's drawn.
inline bool g_resolution_picked = false;
[[nodiscard]] inline int ui_width() { return g_ui_screen.width; }
[[nodiscard]] inline int ui_height() { return g_ui_screen.height; }
// DAT_007a5218: 800x600's rows of inventory.txt and belts.txt, not 640x480's.
[[nodiscard]] inline bool large_screen() { return g_ui_screen.large; }

// The panels' offset (rules::panel_offset): (0x50, 0x3c) at 800x600, none at 640x480.
[[nodiscard]] inline int panel_dx() { return d2d::rules::panel_offset(g_ui_screen)[0]; }
[[nodiscard]] inline int panel_dy() { return d2d::rules::panel_offset(g_ui_screen)[1]; }
// A point of game.exe's 640x480 panel space on the screen: plus the panels' offset.
[[nodiscard]] inline int panel_at_x(int x) { return panel_dx() + x; }
[[nodiscard]] inline int panel_at_y(int y) { return panel_dy() + y; }
// The left panels' foot, H + DAT_007a285c: 540 at 800x600, 480 at 640x480.
[[nodiscard]] inline int panel_foot() { return ui_height() - panel_dy(); }

// Where the camera point (the player's feet) lands in y: the camera sits at player - H/2 + 16
// (FUN_0045b440) and units are drawn 8 below it (FUN_0045afd0), so H/2 - 8. Floors centre on the
// view less the 40-pixel panel instead (FUN_0045aea0 -> FUN_00476000, read in FUN_0044c990), H/2 - 20
// for the camera's cell corner.
[[nodiscard]] inline int camera_screen_y() { return ui_height() / 2 - 8; }
[[nodiscard]] inline int floor_camera_y() { return (ui_height() - 40) / 2; }

}  // namespace d2d::client
