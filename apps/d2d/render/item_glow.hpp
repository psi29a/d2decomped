// SPDX-License-Identifier: GPL-3.0-or-later
// d2d's own: what lies on the ground glows by its label's colour, the best of it under a beam of light (deviations.md #34).
#pragma once

#include "render/draw_list.hpp"

#include <light_colour.hpp>
#include <rules.hpp>

#include <array>
#include <cstdint>
#include <optional>
#include <string_view>

namespace d2d::client {

inline bool g_item_glow = true;          // --toggle item_glow=off

inline constexpr int kBeamHeight = 420;

struct ItemGlow {
    d2d::rules::LightColour colour;
    int strength = 0;                    // of 255, at the middle
    int light_radius = 0, light = 0;     // the light it gives: subtiles, and of 255 at the middle
    bool beam = false;
};

// None for what isn't magic, nor with the toggle off. `rgb`: its label's colour.
[[nodiscard]] std::optional<ItemGlow> item_glow(const d2d::rules::Tables& tables, std::string_view code, const std::array<std::uint8_t, 3>& rgb);
// On the floor round (ground_x, ground_y), `since_ms` after it dropped.
void list_glow(DrawList& list, const ItemGlow& glow, int ground_x, int ground_y, std::uint32_t since_ms);
// Up from there.
void list_beam(DrawList& list, const ItemGlow& glow, int ground_x, int ground_y, int bottom, std::uint32_t since_ms);

}  // namespace d2d::client
