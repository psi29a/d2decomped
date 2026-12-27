// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A click on the Party screen's boxes against game.exe's FUN_0049b990 (party_box_click_cases.inc:
// tools/emu/party_box_click.py --inc): what C->S 0x5d says, and when the hostile box says nothing.
#include <party_hover.hpp>

#include <cstdio>
#include <exception>
#include <iterator>

namespace {

struct Case { int flag, ours, their_level, type, enable; };
constexpr Case kCases[] = {
#include "party_box_click_cases.inc"
};

}  // namespace

int main() try {
    int wrong = 0;
    for (const auto& row : kCases) {
        const auto click = d2d::rules::party_box_click(row.flag, row.ours, row.their_level);
        if (click.type == row.type && (row.type == 0 || click.enable == (row.enable != 0))) continue;
        std::printf("flag %d, ours %d, level %d: type %d on %d, not %d %d\n", row.flag, row.ours, row.their_level, click.type, int(click.enable), row.type, row.enable);
        ++wrong;
    }
    std::printf("test_party_box_click: %zu cases, %d differ\n", std::size(kCases), wrong);
    return wrong == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_party_box_click: %s\n", error.what());
    return 1;
}
