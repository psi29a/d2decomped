// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
#include "input/touch/icon.hpp"

#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <span>
#include <vector>

int main() try {
    using namespace d2d::client::touch;
    const auto square = circular_icon_rect(10, 20, 48, 48, 64, 32);
    assert(square.width == 42 && square.height == 21);
    assert(std::abs(square.scale - 42.f / 64.f) < .001f);
    assert(square.x == 13 && square.y == 34);
    const auto wide = circular_icon_rect(0, 0, 80, 48, 32, 64);
    assert(wide.width == 21 && wide.height == 42); // circle is bounded by the short side
    assert(inside_icon_circle(23, 43, 0, 0, 48, 48));
    assert(!inside_icon_circle(0, 0, 0, 0, 48, 48));
    assert(!inside_icon_circle(24, 24, 0, 0, 48, 48, 24)); // no area inside a full rim
    assert(circular_icon_rect(0, 0, 8, 8, 16, 16, 4).scale == 0.f);
    const std::array<std::uint8_t, 8> art{ 0, 1, 1, 0, 2, 2, 2, 2 };
    const auto icon = circular_icon(0, 0, 48, 48, art, 4, 2);
    assert(icon.left == 3 && icon.top == 14 && icon.width == 42 && icon.pixels.size() == 42U * 21U);
    std::array<int, 3> drawn{};
    for (std::size_t at = 0; at < icon.pixels.size(); ++at) {
        const int column = icon.left + int(at) % icon.width, row = icon.top + int(at) / icon.width;
        const int source = int(at) % icon.width / 11 + (int(at) / icon.width > 10 ? 4 : 0);   // about where in the art
        if (!inside_icon_circle(column, row, 0, 0, 48, 48)) assert(icon.pixels[at] == 0);
        else if (source >= 4 && int(at) / icon.width > 11) assert(icon.pixels[at] == 2);
        ++drawn[icon.pixels[at]];
    }
    assert(drawn[0] > 0 && drawn[1] > 0 && drawn[2] > drawn[1]);
    const auto moved = circular_icon(-24, 80, 48, 48, art, 4, 2);   // the same picture elsewhere, off the screen or not
    assert(moved.left == icon.left - 24 && moved.top == icon.top + 80 && moved.pixels == icon.pixels);
    assert(circular_icon(0, 0, 48, 48, std::span<const std::uint8_t>{}, 4, 2).pixels.empty());
    assert(circular_icon(0, 0, 8, 8, art, 4, 2, 4).pixels.empty());   // all rim

}
 catch (const std::exception& error) {
    std::fprintf(stderr, "touch icon regression: %s\n", error.what());
    return 1;
}
