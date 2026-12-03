// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Hover text read as game.exe reads its string (text_lines): the last line
// on top, a colour carrying on to the lines above until the next code, any
// number of codes a line. FUN_0048be80's name formats (item_format): "%0"..
// each argument in turn, a translation's "a0n1:" grammar part.

#include <colour_text.hpp>
#include <item_text.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <string>
#include <vector>

using namespace d2d::game;
using d2d::tbl::colour_code;

int main() try {
    // A string with a code in each part: the bottom line first in it.
    const auto lines = text_lines(colour_code(3) + "+10 Required Level\nRegenerate Life +10\n" + colour_code(1) + "Cube with" + colour_code(11) + " Rune", 0);
    assert(lines.size() == 3);
    assert(lines[0].colour == 1 && lines[0].text == "Cube with" + colour_code(11) + " Rune");
    assert(lines[1].colour == 3 && lines[1].text == "Regenerate Life +10");   // carried up
    assert(lines[2].colour == 3 && lines[2].text == "+10 Required Level");
    assert(end_colour(lines[0]) == 11);
    // A name with a code and a line break: both lines orange, the top one last.
    const auto orb = text_lines(colour_code(0) + colour_code(8) + "Mystic Orb\nKara's Trinket", 0);
    assert(orb.size() == 2 && orb[0].text == "Kara's Trinket" && orb[0].colour == 8 && orb[1].colour == 8);
    // The price goes on top in the colour the top line ends in.
    std::vector<TextLine> priced = lines;
    add_price_line(priced, "Cost: 5");
    assert(priced.front().colour == 11);

    // The formats: each argument replaces the first of its number.
    assert(item_format("%0 %1 %2", { "Jagged", "Short Sword", "of Frost" }) == "Jagged Short Sword of Frost");
    assert(item_format("%0 %1 %2", { "", "Short Sword", "of Frost" }) == " Short Sword of Frost");
    assert(item_format("%1 %0", { "Superior", "Axe" }) == "Axe Superior");
    assert(item_format("%0 %0", { "a", "b" }) == "a %0");
    // The grammar part: the noun's gender picks the adjective's form; the noun loses its tag.
    assert(item_format("a0n1:%0 %1", { "[ms]Grand[fs]Grande", "[fs]Epee" }) == "Grande Epee");
    assert(item_format("a0n1:%0 %1", { "[ms]Grand[fs]Grande", "Bouclier" }) == "Grand Bouclier");   // no tag: [ms]
    assert(item_format("n0:%0", { "[fs]Epee" }) == "Epee");
    assert(item_format("a0:%0", { "[ms]Grand[fs]Grande" }) == "Grand");
    std::printf("hover codes: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_hover_codes: %s\n", error.what());
    return 1;
}
