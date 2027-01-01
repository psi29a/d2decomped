// SPDX-License-Identifier: GPL-3.0-or-later
// Item hover text drawn (the lines: item_text.hpp).
#pragma once

#include "common.hpp"
#include "scene.hpp"

#include <font.hpp>

#include <array>
#include <cstdint>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {

// `text` from (x, y) on `target` (`target_width` wide, the screen's height)
// as game.exe draws it (tbl::colour_lines): starting in `colour`, each piece
// in the palette its colour code gives (Scene::act_colours; with no act
// PL2, the act palette tinted). `baseline`: y is the baseline
// (Font::draw_tinted_baseline). `lead_tint`: the text before its first
// code tinted so instead (a monster's name). `font`: Scene::font when
// null. Returns the x it ends at.
int draw_colour_text(const Canvas& target, int target_width, const Scene& scene, int x, int y, std::string_view text, int colour,
                     bool baseline = false, const std::array<std::uint8_t, 3>* lead_tint = nullptr, const d2d::font::Font* font = nullptr);

// Hover text box: lines centred over [x0, x1], bottom on `bottom` (below
// `top` instead when it would leave the screen), on a darkened backdrop.
void draw_hover_text(const Canvas& framebuffer, const Scene& scene, const std::vector<TextLine>& lines,
                     int left, int right, int top, int bottom);
// The box's size, for a caller that places it.
[[nodiscard]] std::pair<int, int> hover_text_size(const Scene& scene, const std::vector<TextLine>& lines);
// Where draw_hover_text puts it: {left, top, right, bottom}.
[[nodiscard]] std::array<int, 4> hover_text_box(const Scene& scene, const std::vector<TextLine>& lines, int left, int right, int top, int bottom);
// The same lines in a box placed already (rules::hover_box: {left, top,
// right, bottom}), darkened, each line centred in it.
void draw_hover_lines(const Canvas& framebuffer, const Scene& scene, const std::vector<TextLine>& lines, const std::array<int, 4>& box);

}  // namespace d2d::client
