// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <d2s_items.hpp>

#include <functional>
#include <span>
#include <vector>

namespace d2d::rules {

struct Tables;

struct TradeSide {
    std::vector<d2s::Item>& inventory;
    int& gold;
    int level;
    int columns;
    int rows;
    int gold_offer;
    // The offered items' ids, in any order: in the backpack or on the trade page.
    std::span<const int> item_ids;
    // The recipient's read-only item pickup gate. It runs before either inventory
    // changes and must leave both inventories and gold balances intact.
    std::function<bool(const d2s::Item&)> may_receive;
};

enum class TradeFailure { none, invalid, insufficient_gold, gold_cap, no_room, item_refused, move_failed };

struct TradeResult {
    TradeFailure failure = TradeFailure::none;
    int side = -1;  // 0 or 1 for the affected player, -1 if neither
    bool operator==(const TradeResult&) const = default;
};

// Once both players accept, exchange their offers. A refusal leaves both
// inventories and purses as they were before the offer.
[[nodiscard]] TradeResult accept_player_trade(const Tables& tables, const TradeSide& first, const TradeSide& second);

}  // namespace d2d::rules
