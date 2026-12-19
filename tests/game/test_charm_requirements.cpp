// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// FUN_0055dbc0's pass 1 (rules::settle_requirements): an inventory charm
// counts (FUN_0062ff70) only while it meets FUN_0062eaf0's requirements,
// level included; one short of them has no stats on (gear_active, gear's
// `charm_short`), and game.exe flags no charm 0x4000. Over hand-made
// tables: a charm (ItemType char) needing level 20. An identify
// (FUN_00562590) puts a charm meeting them on at once (FUN_0055fe00).
#include <character.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <inventory.hpp>
#include <rules.hpp>
#include <wear.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

using d2d::d2s::Item;

int main() try {
    d2d::game::GameData game_data;   // its rules are the tables settle() reads, built in place
    auto& tables = game_data.rules;
    tables.types["misc"] = {};
    tables.types["char"] = { .equiv = { "misc", "" } };
    tables.types["helm"] = { .body = { 1, 1 } };
    tables.item_info["cm1"] = { .type = "char", .req_lvl = 20 };
    tables.item_info["cap"] = { .width = 2, .height = 2, .type = "helm", .kind = 1 };

    const auto stored = [](const char* code, int panel) {
        Item made;
        made.code = code;
        made.identified = true;
        made.location = d2d::d2s::item_location::kStored;
        made.panel = panel;
        made.props.push_back({ .stat = d2d::d2s::kStr, .value = 5 });
        return made;
    };
    std::vector<Item> items = { stored("cm1", d2d::d2s::item_panel::kInventory), stored("cm1", d2d::d2s::item_panel::kStash) };
    int level = 10;
    const auto settle = [&] {
        d2d::rules::settle_requirements(tables, items, [&] { return d2d::rules::Wearer{ .cls = d2d::d2s::kSorceress, .str = 20, .dex = 20, .lvl = level }; },
                                        [](const Item&) { return -1; });
    };

    // Level 10: the inventory charm is short and gives nothing; it isn't
    // flagged 0x4000 (no worn pass touches it).
    settle();
    assert(items[0].charm_short && (items[0].flags & 0x4000u) == 0);
    assert(!d2d::game::gear_active(items[0]));
    // Nor on the character panel (panel_stats): its +5 strength isn't there.
    const auto panel_strength = [&] { return d2d::game::panel_stats(game_data, d2d::d2s::Header{}, items, d2d::d2s::Stats{}).bonus[d2d::d2s::kStr]; };
    assert(panel_strength() == 0);
    // The stash's charm isn't an inventory charm: never short, never active.
    assert(!items[1].charm_short && !d2d::game::gear_active(items[1]));
    std::printf("OK: a charm above the level gives nothing\n");

    // Levelling alone changes nothing until the next settle (no caller of
    // FUN_0055dbc0 is a level up); then it counts.
    level = 20;
    assert(items[0].charm_short);
    settle();
    assert(!items[0].charm_short && d2d::game::gear_active(items[0]));
    assert(panel_strength() == 5);
    std::printf("OK: it counts from the next settle once the level is met\n");

    // Unidentified: FUN_0062eaf0 wants it identified.
    items[0].identified = false;
    settle();
    assert(items[0].charm_short && !d2d::game::gear_active(items[0]));
    std::printf("OK: an unidentified charm gives nothing\n");

    // Identified (FUN_00562590 -> FUN_0055fe00): an inventory charm meeting
    // its requirements counts at once, before any settle; one still short of
    // them (the level) stays short.
    d2d::game::Character character;
    character.header.cls = d2d::d2s::kSorceress;
    character.stats.values[d2d::d2s::kStr] = 20;
    character.stats.values[d2d::d2s::kDex] = 20;
    character.stats.values[d2d::d2s::kLevel] = 20;
    character.items = items;
    character.items[0].identified = true;
    d2d::game::charm_identified(game_data, character, character.items[0]);
    assert(!character.items[0].charm_short && d2d::game::gear_active(character.items[0]));
    character.stats.values[d2d::d2s::kLevel] = 10;
    character.items[0].charm_short = true;
    d2d::game::charm_identified(game_data, character, character.items[0]);
    assert(character.items[0].charm_short);
    std::printf("OK: identifying a charm counts it at once when it meets its requirements\n");

    // The charm coming on runs the requirements pass (FUN_0055fe00 -> FUN_0055dbc0): a worn helm
    // needing 25 strength, short at 20 and flagged 0x4000, meets it with the charm's +5 at once.
    tables.item_info["hlm"] = { .width = 2, .height = 2, .type = "helm", .kind = 1, .req_str = 25 };
    character.stats.values[d2d::d2s::kLevel] = 20;
    character.items = { items[0], stored("hlm", 0) };
    character.items[0].identified = false;
    character.items[0].charm_short = true;
    character.items[1].location = d2d::d2s::item_location::kEquipped;
    character.items[1].slot = 1;
    character.items[1].props.clear();
    character.items[1].flags = 0x4000;
    character.items[0].identified = true;
    d2d::game::charm_identified(game_data, character, character.items[0]);
    assert(!character.items[0].charm_short && (character.items[1].flags & 0x4000u) == 0);
    // FUN_0055c2c0 stamps the charm (stats_on), then the pass turns the helm on after it (its own FUN_0055c2c0).
    assert(character.items[0].set_stamp > 0 && character.items[1].set_stamp > character.items[0].set_stamp);
    std::printf("OK: the charm's stats let a worn item through at once (the pass runs)\n");

    // A worn item is never charm_short.
    Item cap = stored("cap", 0);
    cap.location = d2d::d2s::item_location::kEquipped;
    cap.slot = 1;
    items.push_back(std::move(cap));
    settle();
    assert(!items.back().charm_short && d2d::game::gear_active(items.back()));
    std::printf("OK: worn gear isn't a charm\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
