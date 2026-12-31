// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: dcc font game net rules
// test-sources: apps/d2d/session/lan_trade.cpp
// test-includes: apps/d2d
// The trade window over d2d's own LAN trade (session/lan_trade.hpp): the state it draws, the panels its two grids
// read, and what its accept button sends. This runs no window and no game.
#include "session/lan_trade.hpp"

#include <d2s_items.hpp>
#include <protocol.hpp>
#include <world.hpp>
#include <world_trade.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <variant>
#include <vector>

namespace {

using State = d2d::game::PlayerTrade::State;
using Button = d2d::game::cmd::TradeButton;
using d2d::client::lan_trade_accept;
using d2d::client::lan_trade_state;

// Whether the accept sends button `kind` with `value`.
bool sends(const d2d::game::View::Trade& trade, Button::Kind kind, std::uint32_t value = 0) {
    const auto command = lan_trade_accept(trade);
    const auto* button = command ? std::get_if<Button>(&*command) : nullptr;
    return button && button->kind == kind && button->value == value;
}

// Each state, and its accept.
void states() {
    d2d::game::View::Trade trade;
    trade.revision = 12;
    assert(lan_trade_state(trade) == 0 && !lan_trade_accept(trade));
    trade.state = State::asking;
    assert(lan_trade_state(trade) == 1 && !lan_trade_accept(trade));      // only they can answer
    trade.state = State::asked;
    assert(lan_trade_state(trade) == 2 && sends(trade, Button::answer));
    trade.state = State::open;
    assert(lan_trade_state(trade) == 3 && sends(trade, Button::accept, 12));
    trade.they_accepted = true;
    assert(lan_trade_state(trade) == 5 && sends(trade, Button::accept, 12));
    trade.locked = true;
    assert(!lan_trade_accept(trade));
    trade.locked = false;
    trade.state = State::accepted;
    assert(lan_trade_state(trade) == 7 && sends(trade, Button::take_back));
}

// Only what's on the trade page is in the window.
void offers() {
    std::vector<d2d::d2s::Item> items(3);
    for (std::size_t index = 0; index < items.size(); ++index) { items[index].id = int(index) + 1; items[index].location = d2d::d2s::item_location::kStored; }
    items[0].panel = d2d::d2s::item_panel::kInventory;
    items[1].panel = d2d::d2s::item_panel::kTrade;
    items[2].panel = d2d::d2s::item_panel::kTrade;
    items[2].location = d2d::d2s::item_location::kBelt;
    const auto shown = d2d::client::lan_trade_items(items, d2d::client::kOurOfferPanel);
    assert(shown.size() == 1 && shown[0].id == 2 && shown[0].panel == d2d::client::kOurOfferPanel);
}

}  // namespace

// The window's view of a LAN trade.
int main() try {
    states();
    offers();
    std::puts("OK: the trade window of a LAN game");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_lan_trade: %s\n", error.what());
    return 1;
}
