// SPDX-License-Identifier: GPL-3.0-or-later
// The pad's on-screen keyboard (input/pad_keyboard.hpp) drawn over the foot of any screen, with what's typed above its keys.
#pragma once

#include "input/pad_keyboard.hpp"
#include "scene.hpp"

#include <palette.hpp>

#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::client {

// `text`: the field's, its end shown when it's too long. `pal`: the screen's.
void draw_keyboard(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const d2d::palette::Palette& pal, const pad::Keyboard& keyboard, std::string_view text);
// The button that opens it again, on a plate with its top left at (left, top).
void draw_keyboard_hint(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const d2d::palette::Palette& pal, int left, int top);

}  // namespace d2d::client
