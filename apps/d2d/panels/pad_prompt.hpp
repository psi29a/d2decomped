// SPDX-License-Identifier: GPL-3.0-or-later
// The pad's prompts on the game's screens: pad_glyph's icons and text in the
// scene's fonts, at the size and in the look the session set for this frame.
#pragma once

#include "input/pad_glyph.hpp"
#include "scene.hpp"

#include <array>
#include <cstdint>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::client {

// The pad in hand and the prompts' size: 0 standard, 1 larger (a handheld or a TV). Set before the frame's draw.
struct PadPrompts { pad::Family family = pad::Family::Xbox; int size = 0; bool twice = false; };
inline PadPrompts g_pad_prompts;

inline constexpr std::array<std::uint8_t, 3> kPromptGold{ 199, 179, 119 }, kPromptRed{ 255, 110, 96 },
    kPromptFrame{ 255, 224, 140 };

[[nodiscard]] pad::PromptLook prompt_look(const Scene& scene, const std::array<std::uint8_t, 3>& tint = kPromptGold);
[[nodiscard]] int prompt_width(const Scene& scene, std::string_view prompt);
[[nodiscard]] int prompt_height();
// Its top left at (left, top). Returns the right end.
int draw_prompt(std::vector<std::uint8_t>& framebuffer, const Scene& scene, int left, int top, std::string_view prompt,
                const std::array<std::uint8_t, 3>& tint = kPromptGold, const pad::HoldRing& ring = {});
// Centred on `centre` over a dark plate, kept on the screen.
void draw_prompt_plate(std::vector<std::uint8_t>& framebuffer, const Scene& scene, int centre, int top, std::string_view prompt,
                       const std::array<std::uint8_t, 3>& tint = kPromptGold, const pad::HoldRing& ring = {});
// The action bar: the prompts side by side, centred, their last row's foot on `bottom`; a row that fills goes on above.
void draw_prompt_bar(std::vector<std::uint8_t>& framebuffer, const Scene& scene, int bottom, std::span<const std::string> prompts, const pad::HoldRing& ring = {});
// A bright two-pixel frame just inside the box, edged dark on both sides.
void draw_frame(std::vector<std::uint8_t>& framebuffer, int left, int top, int width, int height, const std::array<std::uint8_t, 3>& tint);
// The box's pixels at `kept` / 4 of their light.
void darken_box(std::vector<std::uint8_t>& framebuffer, int left, int top, int width, int height, int kept = 1);

}  // namespace d2d::client
