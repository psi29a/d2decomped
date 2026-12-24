// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// D2Win's scroll bar against game.exe's (scroll_bar_cases.inc: tools/emu/scroll_bar.py inc).
#include <ui/scroll_bar.hpp>

#include <cstdio>
#include <exception>
#include <iterator>

namespace {

struct Step { int session, height, row, last, mouse_x, mouse_y, now, up, down, thumb; };
constexpr Step kSteps[] = {
#include "scroll_bar_cases.inc"
};

}  // namespace

int main() try {
    d2d::rules::ScrollBar bar;
    int session = -1, wrong = 0;
    for (const auto& step : kSteps) {
        if (step.session != session) {
            session = step.session;
            bar = { 585, 457, 12, step.height, step.row, step.last };
        }
        if (step.mouse_y < 0) bar.release();
        else bar.press(step.mouse_x, step.mouse_y);
        if (bar.row != step.now || bar.up_held != (step.up != 0) || bar.down_held != (step.down != 0) || bar.thumb_held != (step.thumb != 0)) {
            std::printf("session %d at (%d, %d): row %d, theirs %d\n", session, step.mouse_x, step.mouse_y, bar.row, step.now);
            ++wrong;
        }
    }
    std::printf("test_scroll_bar: %zu steps, %d differ\n", std::size(kSteps), wrong);
    return wrong == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_scroll_bar: %s\n", error.what());
    return 1;
}
