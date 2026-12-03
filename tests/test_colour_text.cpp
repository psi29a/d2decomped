// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: tbl
// game.exe's text rules (tbl/colour_text.hpp): FUN_00501a80's colour codes
// and line breaks, FUN_00501910 / FUN_00501840's widths.
#include <colour_text.hpp>
#include <text_units.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <string>
#include <string_view>

using namespace d2d::tbl;

namespace {

const std::string kLead(kColourLead);

// One line's runs as "colour:text|...", the empty ones too.
std::string runs_of(std::string_view text, int colour, std::size_t line = 0) {
    std::string out;
    const auto lines = colour_lines(text, colour);
    assert(line < lines.size());
    for (const auto& run : lines[line]) out += std::to_string(run.colour) + ":" + std::string(run.text) + "|";
    return out;
}

}  // namespace

int main() try {
    // A code is 0xff, 'c' and one unit; its colour is that unit minus '0'.
    assert(colour_code(3) == kLead + "c3");
    assert(runs_of("Defense: " + colour_code(3) + "12", 0) == "0:Defense: |3:12|");
    // Any number of them on a line.
    assert(runs_of(kLead + "c1Red" + kLead + "c2Green" + kLead + "c4Gold", 0) == "0:|1:Red|2:Green|4:Gold|");
    // 0x501b40's signed compare: 13 and up is 0; below 0 is kept ('/', -1).
    assert(runs_of(kLead + "c=X", 5) == "5:|0:X|");
    assert(runs_of(kLead + "c;X" + kLead + "c:Y" + kLead + "c<Z", 0) == "0:|11:X|10:Y|12:Z|");
    assert(runs_of(kLead + "c/X", 0) == "0:|-1:X|");
    // 0xff without a 'c' after it is a glyph ('C' too: FUN_00526540 is case-sensitive).
    assert(runs_of(kLead + "x" + kLead + "C1", 2) == "2:" + kLead + "x" + kLead + "C1|");
    // "\xffc" as the last units: colour 0 and the end (0x501b25).
    assert(runs_of("ab" + kLead + "c", 3) == "3:ab|0:|");
    // A line feed starts the next line; the colour carries on.
    // The runs are views of the text: keep it alive while they're read.
    const std::string orb = kLead + "c8Mystic Orb\nKara's Trinket";
    const auto two = colour_lines(orb, 0);
    assert(two.size() == 2 && two[1].size() == 1 && two[1][0].colour == 8 && two[1][0].text == "Kara's Trinket");
    assert(end_colour(kLead + "c1a\nb" + kLead + "c9", 0) == 9);
    // A code at a line's end still changes the colour of the next.
    const std::string ending = "a" + kLead + "c3\nb";
    const auto ended = colour_lines(ending, 0);
    assert(ended[0].back().colour == 3 && ended[1][0].colour == 3);
    assert(plain_text(kLead + "c3+10 Required Level\n" + kLead + "c/Cube") == "+10 Required Level\nCube");

    // Widths: a glyph's advance each; 0xff and the next two units take none,
    // unless the next one is 'm' or 'M' (an 'm's advance, 0x502eb7).
    const auto width = [](char16_t unit) { return unit == u'm' ? 9 : unit == u'W' ? 7 : 5; };
    assert(line_width("ab", width) == 10);
    assert(line_width(colour_code(3) + "ab", width) == 10);
    assert(line_width(kLead + "mxab", width) == 9 + 10);
    assert(line_width(kLead + "Mxab", width) == 9 + 10);
    assert(line_width(kLead + "xyab", width) == 10);   // any unit after 0xff: three units, no width
    assert(line_width("ab\nWWWW", width) == 10);       // up to the line feed
    assert(text_width("ab\nWWWW\nc", width) == 28);    // the widest line
    // The units the draw shows: all but the codes.
    std::string drawn;
    for_each_drawn_unit(kLead + "c1Ab" + kLead + "x", [&](char16_t unit) { append_unit(drawn, unit); });
    assert(drawn == "Ab" + kLead + "x");
    std::puts("colour text: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_colour_text: %s\n", error.what());
    return 1;
}
