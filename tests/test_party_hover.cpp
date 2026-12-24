// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The Party screen's name box against game.exe's (party_name_hover_cases.inc: tools/emu/party_name_hover.py inc), and the
// words where a row's button is.
#include <party_hover.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <iterator>

namespace {

struct Case { int player_class, ours, theirs, hardcore, top, width, height, first, first_colour, second, second_colour; };
constexpr Case kCases[] = {
#include "party_name_hover_cases.inc"
};

}  // namespace

int main() try {
    int wrong = 0;
    for (const auto& row : kCases) {
        const auto hover = d2d::rules::party_hover(row.player_class, row.ours, row.theirs, row.hardcore != 0);
        const bool second = hover.second == row.second && (row.second < 0 || hover.second_colour == row.second_colour);
        if (hover.first == row.first && hover.first_colour == row.first_colour && second) continue;
        std::printf("class %d, ours %d, theirs %d: %x %d %x %d\n", row.player_class, row.ours, row.theirs, unsigned(hover.first), hover.first_colour, unsigned(hover.second), hover.second_colour);
        ++wrong;
    }
    using d2d::rules::party_button_word;
    assert(party_button_word(0, false, false).string == 0x1036 && party_button_word(4, false, false).string == 0x13ef);
    assert(party_button_word(1, false, false).string == 0 && party_button_word(1, true, true).string == 0x1034 && party_button_word(1, true, false).left == 0xaf);
    std::printf("test_party_hover: %zu cases, %d differ\n", std::size(kCases), wrong);
    return wrong == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_party_hover: %s\n", error.what());
    return 1;
}
