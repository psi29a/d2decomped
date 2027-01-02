// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// test-includes: apps/d2d
// test-sources: apps/d2d/items/item_compare.cpp
// The touch bag's comparison: values by their middle, properties by their one number, the rest gained or lost.
#include "items/item_compare.hpp"

#include <item_text.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <string>
#include <string_view>
#include <vector>

int main() try {
    using namespace d2d::game;
    const std::vector<std::string> labels{ "Defense:", "One-Hand Damage:" }, lower{ "Requirements" };
    const std::vector<TextLine> now{ { "Lizard's Cap of Life", kTextBlue }, { "Defense: 15", kTextWhite }, { "Required Level: 5", kTextWhite },
                                     { "+15 to Life", kTextBlue }, { "Requirements -20%", kTextBlue }, { "Adds 1-6 fire damage", kTextBlue }, { "+10 to Mana", kTextBlue } };
    const std::vector<TextLine> worn{ { "Cap", kTextWhite }, { "Defense: 5", kTextWhite }, { "+20 to Life", kTextBlue }, { "Requirements -10%", kTextBlue },
                                      { "Adds 2-3 fire damage", kTextBlue }, { "Cold Resist +8%", kTextBlue } };
    const auto found = d2d::client::item_differences(now, worn, labels, lower);
    const auto says = [&](std::string_view text, bool better) {
        for (const auto& difference : found) if (difference.text == text) return difference.better == better;
        return false;
    };
    assert(says("Defense: +10", true) && says("-5 to Life", false) && says("Requirements -10%", true) && says("+10 to Mana", true));
    assert(says("Adds 1-6 fire damage", true) && says("Lose: Adds 2-3 fire damage", false) && says("Lose: Cold Resist +8%", false));
    assert(found.size() == 7);
    // Damage by its middle; the same item changes nothing.
    const std::vector<TextLine> sword{ { "Sword", kTextWhite }, { "One-Hand Damage: 3 to 8", kTextWhite } }, dagger{ { "Dagger", kTextWhite }, { "One-Hand Damage: 1 to 4", kTextWhite } };
    const auto damage = d2d::client::item_differences(dagger, sword, labels, lower);
    assert(damage.size() == 1 && damage[0].text == "One-Hand Damage: -3" && !damage[0].better);
    assert(d2d::client::item_differences(worn, worn, labels, lower).empty());
    // One property either side of nothing is still one; more is better but for what helps the lower it is.
    const auto one = [&](const char* mine, const char* other) {
        const std::vector<TextLine> first{ { "Ring", kTextBlue }, { mine, kTextBlue } }, second{ { "Ring", kTextBlue }, { other, kTextBlue } };
        const auto both = d2d::client::item_differences(first, second, labels, lower);
        assert(both.size() == 1);
        return both[0];
    };
    assert(one("+5 to Strength", "-5 to Strength").text == "+10 to Strength" && one("+5 to Strength", "-5 to Strength").better);
    assert(one("-5 to Strength", "+5 to Strength").text == "-10 to Strength" && !one("-5 to Strength", "+5 to Strength").better);
    assert(one("-5 to Strength", "-10 to Strength").better && !one("-10 to Strength", "-5 to Strength").better);
    assert(one("Requirements -20%", "Requirements -10%").better && !one("Requirements +15%", "Requirements -10%").better);
    const std::vector<TextLine> plain{ { "Ring", kTextWhite } }, cursed{ { "Ring", kTextBlue }, { "-5 to Strength", kTextBlue }, { "Requirements -20%", kTextBlue } };
    const auto put_on = d2d::client::item_differences(cursed, plain, labels, lower), taken_off = d2d::client::item_differences(plain, cursed, labels, lower);
    assert(put_on.size() == 2 && !put_on[0].better && put_on[1].better && taken_off.size() == 2 && taken_off[0].better && !taken_off[1].better);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_item_compare: %s\n", error.what());
    return 1;
}
