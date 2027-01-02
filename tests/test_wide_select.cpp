// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/frontend/wide_select.cpp
// The widened character screen (frontend/wide_select.hpp), from pictures whose pixels say where they came from.
#include "frontend/wide_select.hpp"

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>

namespace {
using namespace d2d::client;

Picture marked(int width, int height) {
    Picture out(width, height);
    for (int y = 0; y < height; ++y)
        for (int x = 0; x < width; ++x) {
            const auto dot = out.at(x, y);
            dot[0] = std::uint8_t(x % 256); dot[1] = std::uint8_t(y % 256); dot[2] = std::uint8_t(x / 256 * 16 + y / 256); dot[3] = 0xFF;
        }
    return out;
}

bool same(const Picture& one, int x, int y, const Picture& other, int other_x, int other_y) { return std::ranges::equal(one.at(x, y), other.at(other_x, other_y)); }
}  // namespace

int main() try {
    const auto old = marked(800, 600);
    for (const auto& [width, left, right] : { std::array{ 1300, 34, 1101 }, std::array{ 1067, 34, 868 }, std::array{ 800, 34, 601 }, std::array{ 1300, 90, 1101 } }) {
        const auto wide = wide_select(old, width, left, right);
        for (int y = 0; y < 600; ++y) for (int x = 0; x < width; ++x) assert(wide.at(x, y)[3] == 0xFF);   // no hole anywhere
        assert(same(wide, left - 1, 300, old, 33, 300) && same(wide, width - 1, 300, old, 799, 300) && same(wide, right, 20, old, 601, 20));
        assert(same(wide, left, 12, old, 34, 12) && same(wide, right - 1, 12, old, 600, 12) && same(wide, right - 1, 200, old, 600, 200));
    }

    const auto art = marked(168, 60);
    const auto frame = resized(art, 521, 93, 20, false);
    assert(same(frame, 0, 0, art, 0, 0) && same(frame, 520, 92, art, 167, 59) && frame.at(260, 46)[3] == 0 && frame.at(260, 2)[3] == 0xFF);
    const auto whole = resized(art, 260, 122, 26, true);
    assert(same(whole, 26, 0, art, 26, 0) && same(whole, 233, 0, art, 141, 0) && whole.at(130, 61)[3] == 0xFF);   // its sides join both corners

    auto plain = marked(168, 60);
    for (int y = 12; y < 48; ++y) for (int x = 28; x < 140; ++x) std::ranges::fill(plain.at(x, y).first<3>(), std::uint8_t(100 + (x * 7 + y * 3) % 9));
    const auto button = wide_button(plain, 260, 122);
    for (int y = 30; y < 92; ++y) for (int x = 40; x < 220; ++x) assert(std::abs(int(button.at(x, y)[0]) - 104) <= 5);   // stone all over, and no other
    assert(same(button, 0, 0, plain, 0, 0) && same(button, 259, 121, plain, 167, 59));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_wide_select: %s\n", error.what());
    return 1;
}
