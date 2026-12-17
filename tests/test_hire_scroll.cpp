// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The hire list's scroll bar parts against game.exe (hire_scroll_cases.inc, tools/emu/hire_scroll.py): the up arrow
// (FUN_004be720), the down arrow (FUN_004be770) and the track (FUN_004be7c0), each against its own predicate in
// hire_list.hpp, on bars of 0 to 20 cells where the arrows can overlap.
#include <hire_list.hpp>

#include <cstdio>
#include <exception>

namespace {

struct ScrollCase { int left, top, cells, mouse_x, mouse_y, up, down, track; };

constexpr ScrollCase kCases[] = {
#include "hire_scroll_cases.inc"
};

}  // namespace

int main() try {
    int checked = 0;
    for (const auto& bar : kCases) {
        const bool over_up = d2d::rules::list_up_at(bar.left, bar.top, bar.mouse_x, bar.mouse_y);
        const bool over_down = d2d::rules::list_down_at(bar.left, bar.top, bar.cells, bar.mouse_x, bar.mouse_y);
        const bool over_track = d2d::rules::list_track_at(bar.left, bar.top, bar.cells, bar.mouse_x, bar.mouse_y);
        if (int(over_up) != bar.up || int(over_down) != bar.down || int(over_track) != bar.track) {
            std::fprintf(stderr, "bar %d,%d cells %d at %d,%d: d2d %d%d%d, game.exe %d%d%d\n", bar.left, bar.top, bar.cells, bar.mouse_x, bar.mouse_y,
                         int(over_up), int(over_down), int(over_track), bar.up, bar.down, bar.track);
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d scroll bar spots as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_hire_scroll: %s\n", error.what());
    return 1;
}
