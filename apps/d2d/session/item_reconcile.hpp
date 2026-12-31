// SPDX-License-Identifier: GPL-3.0-or-later
// A joined game's own items brought back to where the host has them.
#pragma once

#include <d2s_items.hpp>

#include <cstdint>
#include <functional>
#include <optional>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::client {

// Where a local item stands against the host's copies: the host id of one of `code` at its place
// (a grid cell, a body slot, a belt column, the cursor), 0 none. `taken`: ids already matched.
[[nodiscard]] std::uint32_t host_match(const d2d::d2s::Item& local, const std::unordered_map<std::uint32_t, d2d::d2s::Item>& host,
                                       const std::vector<std::uint32_t>& taken = {});

// d2d moves items locally first and the host may refuse a move (an item put down before the
// host answered its pick-up). With no item traffic in flight, each local item that matches no host
// item takes the place of a host item no local item matches: the same item's (same_item in the .cpp),
// else one of its code. `held` goes back to
// the bags at one when the host has no item of its code on the cursor. Returns the items moved.
// One of ours heard as 0x9d (an item owned by a unit, us the owner) with `action`: `host` (NetGame::own_items)
// and `offered` (the trade's page, NetGame::Trade::ours) as game.exe's client would have it after;
// `theirs` (NetGame::store_items) too, where the partner's offer is drawn from.
void own_item_heard(std::unordered_map<std::uint32_t, d2d::d2s::Item>& host, std::vector<d2d::d2s::Item>& offered,
                    std::unordered_map<std::uint32_t, d2d::d2s::Item>& theirs, std::uint32_t id, int action, d2d::d2s::Item&& item);

// What one of `parent`'s sockets holds (0x9d action 0x13, the owner an item), heard after `parent` in `items`
// (NetGame::own_items, another player's worn ones, a store's). False: no such item there.
bool socketed_heard(std::unordered_map<std::uint32_t, d2d::d2s::Item>& items, std::uint32_t parent, d2d::d2s::Item&& socketed);

// Another player's 0x9d item update, including its equipment component byte.
void worn_item_heard(std::unordered_map<std::uint32_t, d2d::d2s::Item>& worn, std::uint32_t id,
                     int component, d2d::d2s::Item&& item);

// An item's grid size in cells (rules::item_size); empty: 1 x 1.
using ItemSize = std::function<std::pair<int, int>(const d2d::d2s::Item&)>;
// A place that would lie on another local item (a grid's cells by `size_of`, a body slot, a belt box)
// isn't taken: the item stays where it is till a later pass.
int reconcile_items(std::vector<d2d::d2s::Item>& items, std::optional<d2d::d2s::Item>& held,
                    const std::unordered_map<std::uint32_t, d2d::d2s::Item>& host, const ItemSize& size_of = {});

}  // namespace d2d::client
