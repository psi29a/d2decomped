// SPDX-License-Identifier: GPL-3.0-or-later
// How large a pad's words may go where they stand (pad::Config::text_size): the sums, without the drawing.
#pragma once

#include <algorithm>
#include <utility>

namespace d2d::client::pad {

inline constexpr int kTextSizes = 3;                              // standard, handheld, TV
// Names and descriptions, as many times game.exe's size.
[[nodiscard]] constexpr float text_scale(int size) { return size >= 2 ? 1.5f : size == 1 ? 1.25f : 1.f; }

// The largest size up to `wanted` whose words (`measure(size)`: width, height) fit the room; the smallest when none does.
template <class Measure>
[[nodiscard]] int size_that_fits(int wanted, int width, int height, Measure&& measure) {
    for (int size = std::clamp(wanted, 0, kTextSizes - 1); size > 0; --size)
        if (const auto [words_width, words_height] = measure(size); words_width <= width && words_height <= height) return size;
    return 0;
}

// One or two descriptions on a side `width` wide and `height` tall: how large, and whether one goes above the other.
// Never under 1; `second` {0, 0}: there is only one.
struct TipFit { float scale = 1.f; bool stacked = false; };
[[nodiscard]] constexpr TipFit fit_tips(float wanted, int width, int height, std::pair<int, int> first, std::pair<int, int> second, int gap) {
    const auto room = [&](int words_width, int words_height) {
        return std::min({ wanted, float(width) / float(std::max(words_width, 1)), float(height) / float(std::max(words_height, 1)) });
    };
    if (second.first <= 0) return { std::max(1.f, room(first.first, first.second)), false };
    const float beside = room(first.first + gap + second.first, std::max(first.second, second.second));
    const float above = room(std::max(first.first, second.first), first.second + gap + second.second);
    return { std::max({ 1.f, beside, above }), above > beside };
}

}  // namespace d2d::client::pad
