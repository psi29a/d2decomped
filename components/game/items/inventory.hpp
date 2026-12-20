// SPDX-License-Identifier: GPL-3.0-or-later
// The character's items as the rules move them: what an equip check
// sees, the belt in use, a held item put away, a vendor's store.
#pragma once

#include "character.hpp"
#include "gamedata.hpp"
#include "item_text.hpp"

#include <d2s_items.hpp>
#include <drops.hpp>
#include <rules.hpp>
#include <vendor.hpp>
#include <wear.hpp>

#include <cstddef>
#include <optional>
#include <utility>
#include <vector>

namespace d2d::game {

using d2d::rules::Store;

// The strength, dexterity and level an equip check sees: base stats plus
// what the gear adds (gear_props; stats 0 strength, 2 dexterity).
inline d2d::rules::Wearer wearer(const GameData& game_data, int save_cls, const std::vector<d2d::d2s::Item>& items, const d2d::d2s::Stats& stats) {
    d2d::rules::Wearer wearer{ save_cls, int(stats.get(d2d::d2s::kStr)), int(stats.get(d2d::d2s::kDex)),
                          int(stats.get(d2d::d2s::kLevel)) };
    for (const auto& prop : gear_props(game_data, items)) {
        if (prop.stat == d2d::d2s::kStr) wearer.str += prop.value;
        if (prop.stat == d2d::d2s::kDex) wearer.dex += prop.value;
    }
    return wearer;
}

// FUN_0055dbc0 on the character's worn gear (rules::settle_requirements),
// with the strength, dexterity and level an equip check sees. ItemMode.cpp's
// server moves end with it (a hand's item off or on, a break, a mend, a
// swap, into the inventory, a pickup, a stack refill, the corpse), and so
// does a join (FUN_0052d440 -> FUN_0055df00).
inline void settle_requirements(const GameData& game_data, Character& character) {
    const int cls = character.header.cls;
    set_lists_going_on(game_data, character.items);   // the equip handlers' FUN_00663cc0 (.., 1, 1), before the pass flags it
    d2d::rules::settle_requirements(game_data.rules, character.items, [&] { return wearer(game_data, cls, character.items, character.stats); },
                                    [&](const d2d::d2s::Item& item) { return required_level(game_data, item, cls); });
    refresh_set_lists(game_data, character.items);   // its last loop: each worn set piece's lists (FUN_0055c730 / FUN_0055c2c0)
}

// An item just identified: an inventory charm that now meets its
// requirements has its stats on at once, not at the next item move.
void charm_identified(const GameData& game_data, Character& character, d2d::d2s::Item& item);

// Puts a held item back when the game is left: the first free spot of the
// class's inventory grid, else it's kept as d2s location 4 (on the cursor) so it isn't lost.
inline void stow_held(const GameData& game_data, int cls, std::vector<d2d::d2s::Item>& items, std::optional<d2d::d2s::Item>& held) {
    if (!held) return;
    std::vector<const d2d::d2s::Item*> inv;
    for (const auto& item : items) if (item.location == d2d::d2s::item_location::kStored && item.panel == d2d::d2s::item_panel::kInventory) inv.push_back(&item);
    const auto [width, height] = d2d::rules::item_size(game_data.rules, held->code);
    const auto& grid = game_data.inv_layout[std::size_t(cls % 7)];
    const int cols = grid.cols > 0 ? grid.cols : 10, rows = grid.rows > 0 ? grid.rows : 4;
    if (const auto [column, row] = d2d::rules::free_spot(game_data.rules, inv, cols, rows, width, height, true);
        column >= 0 && d2d::rules::put_in_grid(game_data.rules, items, held, d2d::d2s::item_panel::kInventory, cols, rows, column, row))
        return;
    held->location = d2d::d2s::item_location::kCursor;
    items.push_back(std::move(*held));
    held.reset();
}

// The equipped belt's belts.txt index (armor.txt `belt`, FUN_00621ed0), 2
// ("default": one row) without one — as the popup code picks it (0x49906b).
inline int belt_index(const GameData& game_data, const std::vector<d2d::d2s::Item>& items) {
    for (const auto& item : items)
        if (item.location == d2d::d2s::item_location::kEquipped && item.slot == d2d::d2s::body_location::kBelt)
            if (const auto found = game_data.rules.item_info.find(item.code); found != game_data.rules.item_info.end() && found->second.belt >= 0
                && found->second.belt < 7)
                return found->second.belt;
    return 2;
}

// The store for world NPC npc as game.exe fills it (FUN_00576980,
// rules::store_fill): the asks on the proxy seed, each item made off the
// game seed (rules::make_store_item), put on its type's page (ItemTypes
// StorePage: FUN_0062e880; weapons spill onto page 2), one that has no page
// or no room failing (FUN_00560200's spot: rules::free_spot, a store's
// first fit). The permanent items stay buyable.
Store open_store(const GameData& game_data, const Level& level, int npc, int act, int difficulty, int clvl, bool expansion,
                        d2d::rules::Rng& proxy, d2d::rules::Rng& game, std::vector<bool>* found_uniques);

}  // namespace d2d::game
