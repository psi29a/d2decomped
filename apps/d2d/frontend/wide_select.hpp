// SPDX-License-Identifier: GPL-3.0-or-later
// The character screen as wide as a phone: the old 800 x 600 picture with its plain parts repeated, its carved ones at
// their own size, and its stone button in any size. Nothing of it is drawn anew.
#pragma once

#include <cstddef>
#include <cstdint>
#include <span>
#include <vector>

namespace d2d::client {

/** A picture in red, green, blue and alpha. */
struct Picture {
    Picture() = default;
    Picture(int wide, int high) : width(wide), height(high), pixels(std::size_t(wide) * std::size_t(high) * 4) {}
    [[nodiscard]] std::span<const std::uint8_t, 4> at(int x, int y) const { return std::span<const std::uint8_t, 4>(&pixels[place(x, y)], 4); }
    [[nodiscard]] std::span<std::uint8_t, 4> at(int x, int y) { return std::span<std::uint8_t, 4>(&pixels[place(x, y)], 4); }

    int width = 0, height = 0;
    std::vector<std::uint8_t> pixels;

private:
    [[nodiscard]] std::size_t place(int x, int y) const { return (std::size_t(y) * std::size_t(width) + std::size_t(x)) * 4; }
};

/** The screen `width` wide, with its window from `left` to `right`; `old` is the 800 x 600 one. */
[[nodiscard]] Picture wide_select(const Picture& old, int width, int left, int right);
/** Art in another size: its corners as they are, its sides repeated, and its middle too or else left empty. */
[[nodiscard]] Picture resized(const Picture& art, int width, int height, int corner, bool filled);
/** The old screens' stone button in another size. */
[[nodiscard]] Picture wide_button(const Picture& art, int width, int height);

}  // namespace d2d::client
