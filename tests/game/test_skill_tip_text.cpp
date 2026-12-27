// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The skill buttons' tooltip (FUN_004ef990) on made-up rows and strings: the
// Assassin's Attack has a line of its own. No game data.
#include <colour_text.hpp>
#include <skill_text.hpp>

#include "../test_data.hpp"
#include "made_up_strings.hpp"

#include <cstdio>
#include <exception>
#include <span>
#include <string>

namespace {

// A tooltip top to bottom: lines split by '|', each run "<colour>:<text>~".
std::string canonical(std::span<const d2d::game::TextLine> lines) {
    std::string out;
    for (const auto& line : lines) {
        for (const auto& runs : d2d::tbl::colour_lines(line.text, line.colour))
            for (const auto& run : runs) {
                if (run.text.empty()) continue;
                out += std::to_string(run.colour);
                out += ':';
                out += run.text;
                out += '~';
            }
        out += '|';
    }
    return out;
}

int attack_button() {
    d2d::test::TestData made;
    made.data.strings = d2d::test::made_up_table({ { 0xf9e, "", "\n" }, { 1, "Name", "Strike" }, { 2, "Short", "plain blow" } });
    made.data.exp_strings = d2d::test::made_up_table({ { 0x5722 - 20000, "", "Finisher: " } });
    auto& attack = made.skill(0, "Attack");
    attack.str_name = "Name";
    attack.str_short = "Short";
    int failed = 0;
    for (int unit_class = -1; unit_class < 7; ++unit_class) {
        const auto got = canonical(d2d::game::skill_button_tip(made.data, {}, 0, 1, nullptr, unit_class));
        const std::string want = unit_class == 6 ? "0:Strike~|0:Finisher: plain blow~|" : "0:Strike~|0:plain blow~|";
        if (got != want) {
            std::fprintf(stderr, "class %d: '%s', want '%s'\n", unit_class, got.c_str(), want.c_str());
            ++failed;
        }
    }
    return failed;
}

}  // namespace

int main() try {
    return attack_button() == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
