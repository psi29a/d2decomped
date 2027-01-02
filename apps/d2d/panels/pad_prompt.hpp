// SPDX-License-Identifier: GPL-3.0-or-later
// The pad's prompts on the game's screens: pad_glyph's icons and text in the
// scene's fonts, at the size and in the look the session set for this frame.
#pragma once

#include "input/pad_glyph.hpp"
#include "render/canvas.hpp"
#include "scene.hpp"

#include <dc6.hpp>
#include <palette.hpp>

#include <array>
#include <cstdint>
#include <functional>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::client {

// The pad in hand and the prompts' size: 0 standard, 1 a handheld's, 2 a TV's. Set before the frame's draw.
struct PadPrompts {
    pad::Family family = pad::Family::Xbox;
    int size = 0;
    bool twice = false;
    bool menus = false;                                  // a pad plays the screens before the game
    pad::Button confirm = pad::Button::South, back = pad::Button::East;   // there
};
inline PadPrompts g_pad_prompts;

inline constexpr std::array<std::uint8_t, 3> kPromptGold{ 199, 179, 119 }, kPromptRed{ 255, 110, 96 },
    kPromptFrame{ 255, 224, 140 };

// `size`: smaller than the one chosen, where there's no room (fitting_size); -1 the chosen one.
[[nodiscard]] pad::PromptLook prompt_look(const Scene& scene, const std::array<std::uint8_t, 3>& tint = kPromptGold, int size = -1);
[[nodiscard]] int prompt_width(const Scene& scene, std::string_view prompt, int size = -1);
[[nodiscard]] int prompt_height(int size = -1);
// The largest size up to the chosen one that fits the prompt in the room.
[[nodiscard]] int fitting_size(const Scene& scene, std::string_view prompt, int width, int height);
// Its top left at (left, top). Returns the right end.
int draw_prompt(const Canvas& framebuffer, const Scene& scene, int left, int top, std::string_view prompt,
                const std::array<std::uint8_t, 3>& tint = kPromptGold, const pad::HoldRing& ring = {}, int size = -1);
// In the middle of the box, as large as fits it.
void draw_prompt_within(const Canvas& framebuffer, const Scene& scene, const std::array<int, 4>& box, std::string_view prompt,
                        const std::array<std::uint8_t, 3>& tint = kPromptGold);
// Centred on `centre` over a dark plate, kept on the screen.
void draw_prompt_plate(const Canvas& framebuffer, const Scene& scene, int centre, int top, std::string_view prompt,
                       const std::array<std::uint8_t, 3>& tint = kPromptGold, const pad::HoldRing& ring = {});
// The action bar: the prompts side by side, centred, their last row's foot on `bottom`; a row that fills goes on above.
void draw_prompt_bar(const Canvas& framebuffer, const Scene& scene, int bottom, std::span<const std::string> prompts, const pad::HoldRing& ring = {});
// What `paint` puts in the box `from` (left, top, width, height) of a black buffer the canvas's size, `scale` times
// as large at (left, top) and light over what's there.
void draw_enlarged(const Canvas& framebuffer, const std::array<int, 4>& from, int left, int top, float scale,
                   const std::function<void(const Canvas&)>& paint);
// An action's icon in the square at (left, top), at `light` / 4 of its colours: a pale figure on the skill icons' stone,
// from the mini-panel's button for a screen, the game's hand for Interact, a cap for Show Items; Clear's is a barred
// circle. `named` leaves the foot free for a name. False with no icon for it.
bool draw_action_icon(const Canvas& framebuffer, const Scene& scene, int action, int left, int top, int side, int light = 4, bool named = false);
// The same for a thumb's button: only what's in the circle the square is round, or the columns `from` to `to` of it.
struct IconCut { bool thumb = false, round = false; int from = 0, to = 1 << 16; Share share = kOver; };
bool draw_action_icon(const Canvas& framebuffer, const Scene& scene, int action, int left, int top, int side, int light, bool named, const IconCut& cut);
// Where a wheel goes: round the character.
struct WheelPlace { int centre_x = 0, centre_y = 0, ring = 0, inner = 0, outer = 0; };
[[nodiscard]] WheelPlace wheel_place(int screen_width);
inline constexpr int kWheelIcon = 48;                    // a wheel's pictures, a skill icon's size
// A wheel's two rows of prompts: under the ring, or over it where they'd pass `foot`. Returns whether they are under it.
bool draw_wheel_prompts(const Canvas& framebuffer, const Scene& scene, const WheelPlace& place, int foot, const std::array<std::string, 2>& rows);
// A picture in the middle of the box, made smaller to fit, at `light` / 4 of its colours.
void draw_fitted(const Canvas& framebuffer, const d2d::dc6::Frame& frame, const d2d::palette::Palette& pal, const std::array<int, 4>& box, int light = 4);
// The wheels' stone ring between the two radii, gold round both, cut in `wedges` from the top; the `lit` one bright.
void draw_wheel_ring(const Canvas& framebuffer, const Scene& scene, int centre_x, int centre_y, int inner, int outer, int wedges, int lit);
// A bright two-pixel frame just inside the box, edged dark on both sides.
void draw_frame(const Canvas& framebuffer, int left, int top, int width, int height, const std::array<std::uint8_t, 3>& tint);
// A menu's button under a pad: brighter, in a frame.
void draw_menu_light(const Canvas& framebuffer, const std::array<int, 4>& box);
// The box's pixels at `kept` / 4 of their light.
void darken_box(const Canvas& framebuffer, int left, int top, int width, int height, int kept = 1);

}  // namespace d2d::client
