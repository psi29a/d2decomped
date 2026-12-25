// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// A pad's larger words fit where they stand (apps/d2d/input/pad_text.hpp).
#undef NDEBUG
#include "input/pad_text.hpp"

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::client::pad;

int main() try {
    // A prompt 100 wide and 16 tall at the first size, by the sizes' own heights.
    const auto measure = [](int size) { return std::pair{ 100 + 30 * size, 16 + 6 * size }; };
    assert(size_that_fits(2, 160, 28, measure) == 2);
    assert(size_that_fits(2, 159, 28, measure) == 1);                    // too wide by one
    assert(size_that_fits(2, 400, 27, measure) == 1);                    // too tall by one
    assert(size_that_fits(2, 50, 10, measure) == 0);                     // nothing fits: the smallest
    assert(size_that_fits(0, 400, 100, measure) == 0 && size_that_fits(9, 400, 100, measure) == 2);
    for (int wanted = 0; wanted < kTextSizes; ++wanted)
        for (int width = 100; width < 200; ++width) {
            const auto [words_width, words_height] = measure(size_that_fits(wanted, width, 40, measure));
            assert(words_width <= width && words_height <= 40);
        }

    // Descriptions: as large as asked, or as their side of the screen allows, never under game.exe's size.
    for (const float wanted : { 1.f, 1.25f, 1.5f })
        for (int width = 60; width <= 380; width += 40)
            for (int height = 40; height <= 420; height += 38) {
                const auto one = fit_tips(wanted, 400, 420, { width, height }, { 0, 0 }, 6);
                assert(one.scale >= 1.f && one.scale <= wanted && !one.stacked);
                assert(float(width) * one.scale <= 400.5f && float(height) * one.scale <= 420.5f);
                const auto two = fit_tips(wanted, 400, 420, { width, height }, { 150, 120 }, 6);
                const int across = two.stacked ? std::max(width, 150) : width + 6 + 150, down = two.stacked ? height + 6 + 120 : std::max(height, 120);
                assert(two.scale == 1.f || (float(across) * two.scale <= 400.5f && float(down) * two.scale <= 420.5f));
            }
    const auto wide = fit_tips(1.5f, 400, 420, { 190, 80 }, { 190, 80 }, 6);   // side by side leaves no room to grow
    assert(wide.stacked && wide.scale == 1.5f);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pad_text: %s\n", error.what());
    return 1;
}
