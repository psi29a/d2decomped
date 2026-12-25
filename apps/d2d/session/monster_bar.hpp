// SPDX-License-Identifier: GPL-3.0-or-later
// The monster bar's draw with FUN_00452580's gate (rules::unique_label_made): `unique_label` false draws the
// plain Demon / Undead + DescStr label. These overloads supersede the same-named ones in session.hpp, which
// have no caller left.
#pragma once

#include "session.hpp"

#include <array>
#include <cstdint>
#include <vector>

namespace d2d::client {

// FUN_00454ad0: the hovered monster's bar and label in `span`.
void draw_monster_bar(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const Monster& monster, std::array<int, 2> span, bool unique_label);
// session.hpp's view_overlays with the gate.
void view_overlays(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const View& view, int hovered,
                   float camera_x, float camera_y, float hero_x, float hero_y, const Lighting* light, std::array<int, 2> bar_span, bool unique_label);

}  // namespace d2d::client
