// SPDX-License-Identifier: GPL-3.0-or-later
#include "player_trade.hpp"

#include "wear.hpp"

#include <algorithm>
#include <cstddef>
#include <iterator>
#include <optional>
#include <utility>
#include <vector>

namespace d2d::rules {
namespace {

using d2s::Item;

bool in_pack(const Item& item) {
    return item.location == d2s::item_location::kStored && item.panel == d2s::item_panel::kInventory;
}

struct TradeInventory {
    std::vector<Item> kept;
    std::vector<const Item*> offered;
};

std::optional<TradeInventory> split_inventory(const Tables& tables, const TradeSide& side) {
    if (side.columns <= 0 || side.columns > 255 || side.rows <= 0 || side.rows > 255) return std::nullopt;
    TradeInventory result;
    for (const auto& item : side.inventory) {
        const auto count = item.id < 0 ? 0 : std::ranges::count(side.item_ids, item.id);
        if (count > 1 || (count != 0 && !in_pack(item))) return std::nullopt;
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
        auto& incoming = placed.emplace_back(*item);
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

    auto a = split_inventory(tables, first);
    if (!a) return { TradeFailure::invalid, 0 };
    auto b = split_inventory(tables, second);
    if (!b) return { TradeFailure::invalid, 1 };

    if (!place_offers(tables, second, b->kept, a->offered, false)) return { TradeFailure::no_room, 1 };
    if (!place_offers(tables, first, a->kept, b->offered, false)) return { TradeFailure::no_room, 0 };
    if (!may_receive(second, a->offered)) return { TradeFailure::item_refused, 1 };
    if (!may_receive(first, b->offered)) return { TradeFailure::item_refused, 0 };

    auto into_b = place_offers(tables, second, b->kept, a->offered, true);
    if (!into_b) return { TradeFailure::move_failed, 1 };
    auto into_a = place_offers(tables, first, a->kept, b->offered, true);
    if (!into_a) return { TradeFailure::move_failed, 0 };

    a->kept.insert(a->kept.end(), std::make_move_iterator(into_a->begin()), std::make_move_iterator(into_a->end()));
    b->kept.insert(b->kept.end(), std::make_move_iterator(into_b->begin()), std::make_move_iterator(into_b->end()));
    first.inventory.swap(a->kept);
    second.inventory.swap(b->kept);
    first.gold = first.gold - first.gold_offer + second.gold_offer;
    second.gold = second.gold - second.gold_offer + first.gold_offer;
    return {};
}

}  // namespace d2d::rules
