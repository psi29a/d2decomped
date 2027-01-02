// SPDX-License-Identifier: GPL-3.0-or-later
// A trade in d2d's own LAN game (View::trade) as the trade window has it: NetGame::Trade's states, the items on the
// window's two panels, and what its buttons send (docs/research/re/player-trade.md).
#pragma once

#include <d2s_items.hpp>
#include <protocol.hpp>
#include <world.hpp>

#include <optional>
#include <span>
#include <vector>

namespace d2d::client {

// The panels draw_trade reads: the other's offer and ours.
inline constexpr int kTheirOfferPanel = 100, kOurOfferPanel = 101;

// 0 none, 1 we asked, 2 they asked us, 3 open, 5 they accepted, 7 we accepted.
[[nodiscard]] int lan_trade_state(const game::View::Trade& trade);
// The items of an offer, on the window's panel `panel`.
[[nodiscard]] std::vector<d2s::Item> lan_trade_items(std::span<const d2s::Item> items, int panel);
// The accept button (or a request's): what it sends, nothing while no accept is taken.
[[nodiscard]] std::optional<game::Command> lan_trade_accept(const game::View::Trade& trade);

}  // namespace d2d::client
