// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for inventory.hpp.
#include "inventory.hpp"

#include "character.hpp"
#include "gamedata.hpp"
#include "item_text.hpp"
#include "level.hpp"

#include <d2s_items.hpp>
#include <drops.hpp>
#include <rules.hpp>
#include <set_list.hpp>
#include <vendor.hpp>
#include <wear.hpp>

#include <cstddef>
#include <optional>
#include <utility>
#include <vector>

namespace d2d::game {

Store open_store(const GameData& game_data, const Level& level, int npc, int act, int difficulty, int clvl, bool expansion,
                        d2d::rules::Rng& proxy, d2d::rules::Rng& game, std::vector<bool>* found_uniques) {
    const auto& vendor = level.npcs[std::size_t(npc)];
    const auto& tables = game_data.rules;
    Store store;
    store.npc = npc;
    store.npc_id = vendor.id;
    store.hc_idx = vendor.hc_idx;
    store.vendor = d2d::rules::vendor_index(vendor.hc_idx);
    if (store.vendor < 0) return store;
    for (const auto& item : tables.vendor_items[std::size_t(store.vendor)]) if (item.perm) store.perm.push_back(item.code);
    d2d::rules::store_fill(tables, store.vendor, d2d::rules::store_level(clvl, act, difficulty), expansion, proxy, [&](const d2d::rules::StoreAsk& ask) {
        auto made = d2d::rules::make_store_item(tables, ask, difficulty, clvl, expansion, proxy, game, found_uniques);
        if (!made) return false;
        const auto info = tables.item_info.find(made->code);
        const auto type = info != tables.item_info.end() ? tables.types.find(info->second.type) : tables.types.end();
        const int page = type != tables.types.end() ? type->second.store_page : -1;
        return page >= 0 && d2d::rules::store_place(tables, store, page, std::move(*made));
    });
    store.first_tab();
    return store;
}

// FUN_00562590 (an identify: Cain's FUN_00578460, the scroll's FUN_005be230)
// calls FUN_0055fe00(item, player): flag 0x10 on, then for an item in mode 0
// that FUN_0062ff70 takes (an inventory charm, not broken nor flagged, meeting
// its requirements) its stats on (FUN_0055c2c0), the requirements pass
// (FUN_0055dbc0: a worn item the charm's stats now let through comes on) and
// the player resent (FUN_00621000). Any other identify runs no pass (items.md
// "Requirements kept").
// FUN_00562590's own flag 1 (FUN_006280d0(item, 1, 1), InvMode's "item changed") isn't set: it is transient, nothing
// in d2d reads it, and d2d saves only between ticks, where game.exe's update pass (FUN_00553220 -> FUN_00597b00 ->
// FUN_005979b0) has cleared it. Only a game.exe save written before that pass holds it, and take_character drops it.
void charm_identified(const GameData& game_data, Character& character, d2d::d2s::Item& item) {
    if (!d2d::rules::inventory_charm(game_data.rules, item)) return;
    const int cls = character.header.cls;
    const auto who = wearer(game_data, cls, character.items, character.stats);
    if (!d2d::rules::requirements_hold(game_data.rules, character.items, item, who, required_level(game_data, item, cls))) return;
    item.charm_short = false;
    d2d::rules::stats_on(character.items, item);   // FUN_0055c2c0: its stamp the newest
    settle_requirements(game_data, character);
}

}  // namespace d2d::game
