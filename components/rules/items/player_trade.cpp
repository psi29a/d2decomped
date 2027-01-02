// SPDX-License-Identifier: GPL-3.0-or-later
#include "player_trade.hpp"

#include "wear.hpp"

#include <d2s_items.hpp>

#include <algorithm>
#include <iterator>
#include <optional>
#include <vector>

namespace d2d::rules {
namespace {

using d2s::Item;

bool in_pack(const Item& item) {
    return item.location == d2s::item_location::kStored && item.panel == d2s::item_panel::kInventory;
}

// game.exe keeps an offer on page 2 (FUN_00568770); d2d's World does too.
bool on_trade_page(const Item& item) {
    return item.location == d2s::item_location::kStored && item.panel == d2s::item_panel::kTrade;
}

struct TradeInventory {
    std::vector<Item> kept;
    std::vector<const Item*> offered;
};

// One side's items: those offered, and the rest; nothing for a bad grid or an offer that isn't theirs to give.
std::optional<TradeInventory> split_inventory(const Tables& tables, const TradeSide& side) {
    if (side.columns <= 0 || side.columns > 255 || side.rows <= 0 || side.rows > 255) return std::nullopt;
    TradeInventory result;
    for (const auto& item : side.inventory) {
        const auto count = item.id < 0 ? 0 : std::ranges::count(side.item_ids, item.id);
        if (count > 1 || (count != 0 && !in_pack(item) && !on_trade_page(item))) return std::nullopt;
        if (in_pack(item)) {
            const auto [width, height] = item_size(tables, item.code);
            if (width <= 0 || height <= 0 || width > side.columns || height > side.rows || item.column < 0 || item.row < 0 ||
                item.column > side.columns - width || item.row > side.rows - height) return std::nullopt;
        }
        if (count == 0) {
            result.kept.push_back(item);
        } else {
            if (std::ranges::any_of(result.offered, [&](const Item* offered) { return offered->id == item.id; })) return std::nullopt;
            result.offered.push_back(&item);
        }
    }
    if (result.offered.size() != side.item_ids.size()) return std::nullopt;
    return result;
}

// FUN_0063e370 copies the packs (FUN_0063e100), then reserves each offered
// item's footprint (FUN_0063e2e0, FUN_0063e1c0). The scratch grid has no
// player owner. The move into the real pack (FUN_005670e0 -> FUN_00560200)
// uses the player grid's placement order, so it can still fail.
std::optional<std::vector<Item>> place_offers(const Tables& tables, const TradeSide& recipient, const std::vector<Item>& kept,
                                              const std::vector<const Item*>& offered, bool player_grid) {
    std::vector<const Item*> occupied;
    for (const auto& item : kept)
        if (in_pack(item)) occupied.push_back(&item);
    std::vector<Item> placed;
    placed.reserve(offered.size());
    for (const auto* item : offered) {
        const auto [width, height] = item_size(tables, item->code);
        const auto [column, row] = free_spot(tables, occupied, recipient.columns, recipient.rows, width, height, player_grid);
        if (column < 0) return std::nullopt;
        // game.exe makes a new item from the offered one's bits (FUN_0055a2a0)
        // and puts back an ear's name, level and hardcore flag, or a
        // personalized item's name (FUN_00567070). It takes that flag from the
        // giver; the ear's own is the same, its victim (FUN_00558d90) having
        // played in the same mode.
        auto& incoming = placed.emplace_back(*item);
        incoming.panel = d2s::item_panel::kInventory;
        incoming.column = column;
        incoming.row = row;
        occupied.push_back(&incoming);
    }
    return placed;
}

TradeResult check_gold(const TradeSide& sender, const TradeSide& recipient, int sender_index) {
    if (sender.gold_offer > sender.gold) return { TradeFailure::insufficient_gold, sender_index };
    if (sender.gold_offer != 0 && static_cast<long long>(recipient.gold) + sender.gold_offer > 10000LL * recipient.level)
        return { TradeFailure::gold_cap, 1 - sender_index };
    return {};
}

// FUN_005672d0 (the giver, the taker): the giver's items on the trade page in
// inventory order, each put to the taker's gate (FUN_0055cc90), up to the
// first refusal.
bool may_receive(const TradeSide& recipient, const std::vector<const Item*>& offered) {
    return std::ranges::all_of(offered, [&](const Item* item) { return recipient.may_receive && recipient.may_receive(*item); });
}

}  // namespace

// FUN_00567c70: gross gold checks, inventory fit in each direction, item
// pickup gates, both moves, then gold. FUN_00567b00 restores both backups
// on a failure. Stage both moves so a failure publishes neither one.
TradeResult accept_player_trade(const Tables& tables, const TradeSide& first, const TradeSide& second) {
    if (&first.inventory == &second.inventory || &first.gold == &second.gold) return { TradeFailure::invalid };
    if (first.gold < 0 || first.gold_offer < 0 || first.level <= 0 || first.level > 255) return { TradeFailure::invalid, 0 };
    if (second.gold < 0 || second.gold_offer < 0 || second.level <= 0 || second.level > 255) return { TradeFailure::invalid, 1 };

    if (const auto result = check_gold(first, second, 0); result.failure != TradeFailure::none) return result;
    if (const auto result = check_gold(second, first, 1); result.failure != TradeFailure::none) return result;

    auto first_pack = split_inventory(tables, first);
    if (!first_pack) return { TradeFailure::invalid, 0 };
    auto second_pack = split_inventory(tables, second);
    if (!second_pack) return { TradeFailure::invalid, 1 };

    if (!place_offers(tables, second, second_pack->kept, first_pack->offered, false)) return { TradeFailure::no_room, 1 };
    if (!place_offers(tables, first, first_pack->kept, second_pack->offered, false)) return { TradeFailure::no_room, 0 };
    if (!may_receive(second, first_pack->offered)) return { TradeFailure::item_refused, 1 };
    if (!may_receive(first, second_pack->offered)) return { TradeFailure::item_refused, 0 };

    auto into_second = place_offers(tables, second, second_pack->kept, first_pack->offered, true);
    if (!into_second) return { TradeFailure::move_failed, 1 };
    auto into_first = place_offers(tables, first, first_pack->kept, second_pack->offered, true);
    if (!into_first) return { TradeFailure::move_failed, 0 };

    first_pack->kept.insert(first_pack->kept.end(), std::make_move_iterator(into_first->begin()), std::make_move_iterator(into_first->end()));
    second_pack->kept.insert(second_pack->kept.end(), std::make_move_iterator(into_second->begin()), std::make_move_iterator(into_second->end()));
    first.inventory.swap(first_pack->kept);
    second.inventory.swap(second_pack->kept);
    first.gold = first.gold - first.gold_offer + second.gold_offer;
    second.gold = second.gold - second.gold_offer + first.gold_offer;
    return {};
}

}  // namespace d2d::rules
