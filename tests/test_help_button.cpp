// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The Help button's box (FUN_004952b0), its corners in and a pixel out, on both screens.
#include <help_button.hpp>

#include <array>
#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>

int main() try {
    using d2d::rules::over_help_button;
    for (const auto& [width, height] : std::array{ std::pair{ 640, 480 }, std::pair{ 800, 600 } }) {
        const int left = width - 75, right = width - 40, top = height - 196, bottom = height - 160;
        assert(over_help_button(left, top, width, height) && over_help_button(right, bottom, width, height));
        assert(!over_help_button(left - 1, top, width, height) && !over_help_button(right + 1, bottom, width, height));
        assert(!over_help_button(left, top - 1, width, height) && !over_help_button(right, bottom + 1, width, height));
    }
    std::puts("test_help_button: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_help_button: %s\n", error.what());
    return 1;
}
