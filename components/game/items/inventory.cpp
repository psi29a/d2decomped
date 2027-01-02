// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for inventory.hpp.
#include "inventory.hpp"

#include "character.hpp"
#include "gamedata.hpp"
#include "item_text.hpp"
#include "level.hpp"

#include <d2s_items.hpp>
#include <drops.hpp>
#include <hotkey.hpp>
#include <rules.hpp>
#include <set_list.hpp>
#include <vendor.hpp>
#include <wear.hpp>

#include <algorithm>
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

d2d::rules::Wearer wearer(const GameData& game_data, int save_cls, const std::vector<d2d::d2s::Item>& items, const d2d::d2s::Stats& stats) {
    d2d::rules::Wearer wearer{ save_cls, int(stats.get(d2d::d2s::kStr)), int(stats.get(d2d::d2s::kDex)),
                          int(stats.get(d2d::d2s::kLevel)) };
    for (const auto& prop : gear_props(game_data, items)) {
        if (prop.stat == d2d::d2s::kStr) wearer.str += prop.value;
        if (prop.stat == d2d::d2s::kDex) wearer.dex += prop.value;
    }
    return wearer;
}

void settle_requirements(const GameData& game_data, Character& character) {
    const int cls = character.header.cls;
    set_lists_going_on(game_data, character.items);   // the equip handlers' FUN_00663cc0 (.., 1, 1), before the pass flags it
    d2d::rules::settle_requirements(game_data.rules, character.items, [&] { return wearer(game_data, cls, character.items, character.stats); },
                                    [&](const d2d::d2s::Item& item) { return required_level(game_data, item, cls); });
    refresh_set_lists(game_data, character.items);   // its last loop: each worn set piece's lists (FUN_0055c730 / FUN_0055c2c0)
}

d2d::d2s::SkillPlaces places_to_ids(const d2d::d2s::SkillPlaces& places, const std::vector<d2d::d2s::Item>& items) {
    const auto id_at = [&](int place) { return place > 0 && std::size_t(place) <= items.size() ? items[std::size_t(place) - 1].id : -1; };
    d2d::d2s::SkillPlaces ids;
    std::ranges::transform(places.hotkeys, ids.hotkeys.begin(), id_at);
    ids.left = id_at(places.left);
    ids.right = id_at(places.right);
    return ids;
}

d2d::d2s::SkillPlaces ids_to_places(const d2d::d2s::SkillPlaces& ids, const std::vector<d2d::d2s::Item>& written) {
    const auto place_of = [&](int id) {
        const auto found = id < 0 ? written.end() : std::ranges::find(written, id, &d2d::d2s::Item::id);
        return found == written.end() ? 0 : int(found - written.begin()) + 1;
    };
    d2d::d2s::SkillPlaces places;
    std::ranges::transform(ids.hotkeys, places.hotkeys.begin(), place_of);
    places.left = place_of(ids.left);
    places.right = place_of(ids.right);
    return places;
}

bool stow_in_bags(const GameData& game_data, int cls, std::vector<d2d::d2s::Item>& items, std::optional<d2d::d2s::Item>& held) {
    if (!held) return false;
    std::vector<const d2d::d2s::Item*> inv;
    for (const auto& item : items) if (item.location == d2d::d2s::item_location::kStored && item.panel == d2d::d2s::item_panel::kInventory) inv.push_back(&item);
    const auto [width, height] = d2d::rules::item_size(game_data.rules, held->code);
    const auto& grid = game_data.inv_layout[std::size_t(cls % 7)];
    const int cols = grid.cols > 0 ? grid.cols : 10, rows = grid.rows > 0 ? grid.rows : 4;
    const auto [column, row] = d2d::rules::free_spot(game_data.rules, inv, cols, rows, width, height, true);
    return column >= 0 && d2d::rules::put_in_grid(game_data.rules, items, held, d2d::d2s::item_panel::kInventory, cols, rows, column, row);
}

void stow_held(const GameData& game_data, int cls, std::vector<d2d::d2s::Item>& items, std::optional<d2d::d2s::Item>& held) {
    if (!held || stow_in_bags(game_data, cls, items, held)) return;
    held->location = d2d::d2s::item_location::kCursor;
    items.push_back(std::move(*held));
    held.reset();
}

int belt_index(const GameData& game_data, const std::vector<d2d::d2s::Item>& items) {
    for (const auto& item : items)
        if (item.location == d2d::d2s::item_location::kEquipped && item.slot == d2d::d2s::body_location::kBelt)
            if (const auto found = game_data.rules.item_info.find(item.code); found != game_data.rules.item_info.end() && found->second.belt >= 0
                && found->second.belt < 7)
                return found->second.belt;
    return 2;
}

}  // namespace d2d::game
