// SPDX-License-Identifier: GPL-3.0-or-later
// The World (world.hpp): the actor's scroll and tome counts as its items
// move (rules/items/tome_count.hpp). The rest is in this directory.
#include "world.hpp"

#include "gamedata.hpp"

#include <d2s_items.hpp>
#include <item_price.hpp>
#include <tome_count.hpp>
#include <wear.hpp>

#include <algorithm>
#include <cstdint>
#include <optional>
#include <vector>

namespace d2d::game {

// A count set (FUN_00645120, sent as S->C 0x22): at 0, each hand asked
// whose skill it is goes to Attack (FUN_005701b0(player, hand, 0, -1); a
// right hand's set clears state 0x55 as any but skill 5 does, 0x5701db).
auto World::tome_apply(const std::optional<d2d::rules::TomeChange>& change) -> void {
        if (!change || change->count != 0) return;
        auto& header = actor->character.header;
        if (change->clear_left && header.left_skill == std::uint32_t(change->skill)) header.left_skill = 0;
        if (change->clear_right && header.right_skill == std::uint32_t(change->skill)) {
            header.right_skill = 0;
            actor->no_mana_regen = false;
            actor->aura = 0;
        }
    }

// FUN_0055c270 (ECX owner, EDX item): fatal 0x24d on a null one; only a
// player (unit type 0) runs FUN_0055c110 with 1. d2d's World keeps
// players' items only.
auto World::tome_add(const d2d::d2s::Item& item) -> void { tome_apply(d2d::rules::tome_update(game_data->rules, actor->tomes, item, true)); }

// FUN_0055c6e0: the same with 0 (fatal 0x394 on a null one).
auto World::tome_remove(const d2d::d2s::Item& item) -> void { tome_apply(d2d::rules::tome_update(game_data->rules, actor->tomes, item, false)); }

// FUN_0055fa40. Its zeroing pass clears no hand; its adds can't reach 0.
// ponytail: game.exe rebuilds at the stash's operate (FUN_005bf0c0, run
// here), its close button (FUN_00564d50 0x12), the cube's close
// (FUN_00566ae0 0x17, FUN_00567330) and a trade's end (FUN_00567c70);
// d2d's client sends no close and its World has no trades.
auto World::tome_rebuild() -> void {
        for (const auto& change : d2d::rules::tome_rebuild(game_data->rules, actor->tomes, actor->character.items)) tome_apply(change);
    }

// A scroll or tome skill's do (srvdofunc 113, FUN_005bf3d0): over the
// inventory's list, the first item that feeds `skill`, a book (ItemTypes
// 0x12) by its BookSkill with stat 0x46 above 0, else a scroll (0x16) by
// its ScrollSkill. Stored (node kind 1, any page) it's read as a use
// (FUN_0055e170); in the belt (2) as a belt use (FUN_00562390); worn, or
// none at all, nothing happens (no portal).
// ponytail: the read is a Town Portal one only (books.txt pSpell 2,
// FUN_005be290, World::read_portal); the belt use's column shift
// (FUN_0055edc0) isn't run.
auto World::read_skill_item(int skill, std::uint32_t now_ms) -> void {
        const auto& tables = game_data->rules;
        auto& items = actor->character.items;
        const auto feeds = [&](const d2d::d2s::Item& item) {
            if (d2d::rules::tome_skill(tables, item) != skill) return false;
            const auto* info = d2d::rules::info_of(tables, item);
            const bool book = info && d2d::rules::type_is(tables, info->type, "book");
            return !book || item.quantity > 0;
        };
        const auto found = std::ranges::find_if(items, feeds);
        if (found == items.end()) return;
        if (found->location != d2d::d2s::item_location::kStored && found->location != d2d::d2s::item_location::kBelt) return;
        if (found->code == "tsc" || found->code == "tbk") read_portal(found, now_ms);
    }

auto World::item_ids_now() const -> std::vector<int> {
        std::vector<int> ids;
        ids.reserve(actor->character.items.size());
        for (const auto& item : actor->character.items) ids.push_back(item.id);
        return ids;
    }

auto World::tome_add_new(const std::vector<int>& before) -> void {
        for (const auto& item : actor->character.items)
            if (!std::ranges::contains(before, item.id)) tome_add(item);
    }

}  // namespace d2d::game
