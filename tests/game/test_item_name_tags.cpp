// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A translation's names start with a gender tag ("[fs]Hache"). A name on a
// line of its own loses it (FUN_004834a0, from FUN_0048c060): the base
// under a unique, a set or a rare, a plain or unidentified item, and the
// unique's own name; not a set's own name. An Items row with SkipName (+0x144, 0x48c988) names
// no base under its unique. Made-up tables; no game data.

#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <item_text.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <exception>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

bool shows(const std::vector<TextLine>& lines, const std::string& text) {
    return std::ranges::any_of(lines, [&](const TextLine& line) { return line.text == text; });
}

bool shows_tag(const std::vector<TextLine>& lines) {
    return std::ranges::any_of(lines, [](const TextLine& line) { return line.text.find("[fs]") != std::string::npos || line.text.find("[ms]") != std::string::npos; });
}

}  // namespace

int main() try {
    assert(after_gender_tag("[fs]Hache") == "Hache");
    assert(after_gender_tag("Hache") == "Hache");
    assert(after_gender_tag("[ms]Grand[fs]Grande") == "Grande");          // the last ']'
    assert(after_gender_tag("ab]c") == "ab]c");                           // no '[' three units before it
    assert(after_gender_tag("[x]Hache") == "[x]Hache");
    assert(after_gender_tag("[fs]Épée") == "Épée");                       // units, not bytes
    assert(after_gender_tag("é[fs]") == "");

    GameData game_data;                                    // names with no text show their key
    game_data.rules.item_info["hax"].namestr = "[fs]Hache";
    game_data.rules.item_info["hst"].namestr = "[ms]Bâton";
    game_data.rules.item_base["hax"];
    game_data.rules.item_base["hst"].skip_name = true;
    game_data.item_names.unique = { "[fs]La Morsure", "[ms]Bâton Horadrique" };
    game_data.item_names.set = { "[fs]La Lame" };

    d2d::d2s::Item axe;
    axe.code = "hax";
    axe.quality = 2;
    axe.identified = true;
    assert(item_label(game_data, axe, 0).text == "Hache");
    axe.identified = false;
    axe.quality = 7;
    assert(item_label(game_data, axe, 0).text == "Hache");

    axe.identified = true;
    axe.unique_id = 0;
    const auto unique = item_lines(game_data, axe, 1);
    assert(!shows_tag(unique));
    assert(shows(unique, "La Morsure") && shows(unique, "Hache"));

    axe.quality = 5;
    axe.set_id = 0;
    const auto set = item_lines(game_data, axe, 1);
    assert(shows(set, "Hache") && !shows(set, "[fs]Hache"));
    assert(shows(set, "[fs]La Lame"));                    // the set's own name: FUN_0048be80 alone, no strip

    d2d::d2s::Item staff;
    staff.code = "hst";
    staff.quality = 7;
    staff.identified = true;
    staff.unique_id = 1;
    const auto skipped = item_lines(game_data, staff, 1);
    assert(shows(skipped, "Bâton Horadrique"));
    assert(!shows(skipped, "Bâton"));                     // SkipName: no base line
    assert(!shows_tag(skipped));

    std::puts("item name tags: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_item_name_tags: %s\n", error.what());
    return 1;
}
