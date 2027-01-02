// SPDX-License-Identifier: GPL-3.0-or-later
// The World (world.hpp): the actor's scroll and tome counts as its items
// move (rules/items/tome_count.hpp). The rest is in this directory.
#include "world.hpp"

#include "gamedata.hpp"

#include <d2s_items.hpp>
#include <item_price.hpp>
#include <tome_count.hpp>
#include <wear.hpp>
#include <world/events.hpp>

#include <algorithm>
#include <cstdint>
#include <optional>
#include <utility>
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
// game.exe rebuilds at the stash's operate and the Cube's opening (both
// FUN_005bf0c0), their close buttons (FUN_00564d50 0x12, FUN_00566ae0 0x17:
// cmd::CloseStorage) and the Cube's interaction ended at a death
// (FUN_005350f0 -> FUN_00567330: World::tick).
// ponytail: a trade's end (FUN_00567c70, FUN_005679e0) rebuilds too; d2d's
// World has no trades (rules::may_receive has no caller).
auto World::tome_rebuild() -> void {
        for (const auto& change : d2d::rules::tome_rebuild(game_data->rules, actor->tomes, actor->character.items)) tome_apply(change);
    }

// A scroll or tome skill's do (srvdofunc 113, FUN_005bf3d0): over the
// inventory's list, the first item that feeds `skill`, a book (ItemTypes
// 0x12) by its BookSkill with stat 0x46 above 0, else a scroll (0x16) by
// its ScrollSkill. Stored (node kind 1, any page) it's read as a use
// (FUN_0055e170); in the belt (2) as a belt use (FUN_00562390); worn, or
// none at all, nothing happens (no portal). A belt scroll read drops its
// column (FUN_0055edc0, in World::read_portal). The use runs its books.txt
// pSpell's pair at 0x741790 (FUN_005bf240): Town Portal's (2) FUN_005be290
// (World::read_portal); Identify's (1) first FUN_005be130, the use cursor
// sent (S->C 0x3f, ev::UseCursor), the identify itself at the client's pick.
auto World::read_skill_item(int skill, std::uint32_t now_ms) -> void {
        const auto& tables = game_data->rules;
        auto& items = actor->character.items;
        const auto feeds = [&](const d2d::d2s::Item& item) {
            if (d2d::rules::tome_skill(tables, item) != skill) return false;
            const auto* info = d2d::rules::info_of(tables, item);
            const bool book = info && d2d::rules::type_is(tables, info->type, "book");
            // 0x5bf3e9: the first book with a charge, or scroll, of the skill.
            return !book || item.quantity > 0;
        };
        const auto found = std::ranges::find_if(items, feeds);
        if (found == items.end()) return;
        if (found->location != d2d::d2s::item_location::kStored && found->location != d2d::d2s::item_location::kBelt) return;
        if (found->code == "tsc" || found->code == "tbk") read_portal(found, now_ms);
        else if (found->code == "isc" || found->code == "ibk") actor->events.push_back(ev::UseCursor{ found->id });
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

auto World::item_quantities_now() const -> std::vector<std::pair<int, int>> {
        std::vector<std::pair<int, int>> quantities;
        quantities.reserve(actor->character.items.size());
        for (const auto& item : actor->character.items) quantities.emplace_back(item.id, item.quantity);
        return quantities;
    }

// FUN_00563560's stacking (FUN_00560020): a scroll into a carried tome
// (FUN_0055ef20: FUN_0055c070(1) on the tome, EAX at 0x55f0e7) or a tome
// into one (FUN_0055d370: FUN_0055c070 with what moved, both type 0x12).
// The item keeps its id, so tome_add_new doesn't see it; an item without
// a skill (arrows into a quiver) changes nothing.
auto World::tome_add_grown(const std::vector<std::pair<int, int>>& before) -> void {
        for (const auto& item : actor->character.items) {
            const auto found = std::ranges::find(before, item.id, &std::pair<int, int>::first);
            if (found != before.end() && item.quantity > found->second)
                tome_apply(d2d::rules::tome_delta(game_data->rules, actor->tomes, item, item.quantity - found->second));
        }
    }

}  // namespace d2d::game
