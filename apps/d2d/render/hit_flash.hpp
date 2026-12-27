// SPDX-License-Identifier: GPL-3.0-or-later
// The Glide and Direct3D drivers' mark on a monster that's struck or blocks: its shape behind it, a pixel wider all round,
// in its life's colour. Off by default (deviations.md): neither software driver draws it.
#pragma once

#include "render/draw_list.hpp"

#include <dcc.hpp>
#include <palette.hpp>

#include <array>
#include <cstdint>
#include <string_view>

namespace d2d::client {

inline bool g_hit_flash = false;         // --toggle hit_flash=on

using FlashColour = std::array<std::uint8_t, 3>;

// Whether a monster `since_ms` into `mode` shows it.
[[nodiscard]] bool hit_flashes(std::string_view mode, std::uint32_t since_ms);
// Blue for a monster to talk to (MonStats interact), else by its life: green, yellow, red.
[[nodiscard]] FlashColour life_tint(bool interact, int life, int max_life);
// One layer's; `palette` all in the one colour (flash_palette), kept as long as the list.
void list_hit_flash(DrawList& list, const d2d::dcc::Frame& frame, const d2d::palette::Palette& palette, int anchor_x, int anchor_y, int bottom);
[[nodiscard]] d2d::palette::Palette flash_palette(const d2d::palette::Palette& pal, const FlashColour& colour);

}  // namespace d2d::client
