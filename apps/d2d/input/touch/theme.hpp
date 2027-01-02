// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "input/touch/layout.hpp"
#include "render/canvas.hpp"
#include "render/draw_list.hpp"

#include <palette.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <span>

namespace d2d::client::touch {

// Match the native HUD's stamina colour thresholds and requested palette colours.
std::array<int, 3> stamina_colour(std::int64_t current, std::int64_t maximum, bool blue);

inline bool points_available(std::int64_t points) { return points > 0; }

// Pick the strongest red actually present in the native level notification art.
// Index zero is transparent in DC6 sprites. An empty result means the art or
// its palette was unavailable, so callers can retain the normal styling.
template <typename Colour>
inline std::array<int, 3> notification_colour(std::span<const std::uint8_t> indices,
                                               std::span<const Colour> palette) {
    std::array<int, 3> result{};
    int best = 0;
    for (const auto index : indices) {
        if (index == 0 || std::size_t(index) >= palette.size()) continue;
        const auto& colour = palette[index];
        const int score = int(colour.r) - std::max(int(colour.g), int(colour.b));
        if (score > best) { best = score; result = { colour.r, colour.g, colour.b }; }
    }
    return result;
}

enum class ButtonState { Normal, Active, Pressed, Disabled };

// Draw a deterministic dark stone face with a directional, aged bronze bevel.
// Squared distances keep the per-pixel work small.
void draw_button_face(Sketch& face,
                             float x, float y, float box_width, float box_height,
                             ButtonState state = ButtonState::Normal);

/** How wide a round button's edge is: stone outside, a bronze lip inside. */
[[nodiscard]] float edge_width(float diameter);
enum class EdgeState : std::uint8_t { Plain, Pressed, Off };
/** The stone's own grain at a place: how far from its mean, as a share of it. */
using Grain = std::function<float(int x, int y)>;
/** These three, round (0, 0): a button's edge, its stone alone without `lip`; what's under it, its shadow, a glow and a dark middle; and the move stick's ring. */
void draw_stone_rim(Sketch& sketch, float radius, float wide, bool lip, EdgeState state, const Grain& grain);
inline constexpr int kGlowOut = 15;                          // how far past the edge a glow or a shadow goes
/** A glow round a button, soft outside and nothing within its edge. */
void draw_button_glow(Sketch& sketch, float radius, const std::array<int, 3>& glow);
void draw_button_ground(Sketch& sketch, float radius, float wide, const std::array<int, 3>* glow);
/** A gauge round a button, filled clockwise from its top. */
void draw_gauge_ring(Sketch& sketch, float inner, float outer, float share);
/** Stamina as `share` of an arc open at the foot, which empties from both ends to its top: a thumb hides its left end. */
void draw_stamina_ring(Sketch& sketch, float radius, float share, const std::array<int, 3>& colour, bool lit);

// Carry the notification artwork's red through the stone face and bevel,
// keeping their existing shading so the control remains legible.
void tint_notification_face(Sketch& face,
                                   float x, float y, float box_width, float box_height,
                                   const std::array<int, 3>& colour);

// The part of a button inside its bevel, and what a state leaves of the artwork drawn there.
void mark_button_art(Sketch& mark, float x, float y, float box_width, float box_height);
[[nodiscard]] Share button_art_share(ButtonState state);

} // namespace d2d::client::touch
