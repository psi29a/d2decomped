// SPDX-License-Identifier: GPL-3.0-or-later
// The iso geometry.
#pragma once

namespace d2d::game {

// D2 iso-diamond tile dimensions. Each cell footprint = 160x80; each
// step in x moves (+80, +40) on screen, each step in y moves (-80, +40).
// A subtile is (x - y) * 16, (x + y) * 8 (FUN_00643260), a tile 5 of
// them (FUN_00643310).
constexpr int kIsoW = 160;
constexpr int kIsoH = 80;

}  // namespace d2d::game
