// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for session/lan_trade.hpp.
#include "session/lan_trade.hpp"

#include <d2s_items.hpp>
#include <protocol.hpp>
#include <world.hpp>
#include <world_trade.hpp>

#include <optional>
#include <span>
#include <vector>

namespace d2d::client {

// The client's trade state (0x7c0e7c) from what S->C 0x77 told it (0x4b8cf0): our own accept shows over theirs.
int lan_trade_state(const game::View::Trade& trade) {
    using State = game::PlayerTrade::State;
    switch (trade.state) {
    case State::none: return 0;
    case State::asking: return 1;
    case State::asked: return 2;
    case State::open: return trade.they_accepted ? 5 : 3;
    case State::accepted: return 7;
    }
    return 0;
}

// Ours are among the character's items, on the trade page; theirs come with the View. Those on no trade page are left out.
std::vector<d2s::Item> lan_trade_items(std::span<const d2s::Item> items, int panel) {
    std::vector<d2s::Item> out;
    for (const auto& item : items) {
        if (item.location != d2s::item_location::kStored || item.panel != d2s::item_panel::kTrade) continue;
        out.push_back(item);
        out.back().panel = panel;
    }
    return out;
}

// A request's is C->S 0x4f 3; the window's 4 (FUN_004b9070), and pressed again 7 (FUN_004b90b0). The accept names the
// offers it was pressed on (cmd::TradeButton's value).
std::optional<game::Command> lan_trade_accept(const game::View::Trade& trade) {
    using Button = game::cmd::TradeButton;
    switch (lan_trade_state(trade)) {
    case 2: return Button{ Button::answer };
    case 3:
    case 5: if (!trade.locked) return Button{ Button::accept, trade.revision }; break;
    case 7: return Button{ Button::take_back };
    default: break;
    }
    return std::nullopt;
}

}  // namespace d2d::client
