// SPDX-License-Identifier: GPL-3.0-or-later
// Which slot a pad's hold A puts a carried item in, and which worn one
// Compare shows beside it (deviations.md): an empty slot first.
#pragma once

#include <d2s_items.hpp>
#include <wear.hpp>

#include <vector>

namespace d2d::client {

struct EquipChoice {
    bool wearable = false;                        // it has a body slot at all
    int slot = -1;                                // the slot it goes in, or -1: refused
    int replaces = -1;                            // the item that comes off into the hand, by id, or -1
    bool no_room = false;                         // refused only because what comes off has nowhere to go
};

// The worn items it could replace, by id: none, one, or both hands' or rings'.
[[nodiscard]] std::vector<int> worn_beside(const d2d::rules::Tables& tables, const std::vector<d2d::d2s::Item>& items, const d2d::d2s::Item& item);

// `compared`: the worn item Compare shows (its slot goes before the other full one), or -1.
[[nodiscard]] EquipChoice equip_choice(const d2d::rules::Tables& tables, const std::vector<d2d::d2s::Item>& items, int id, const d2d::rules::Wearer& wearer,
                                       int required_level, int cols, int rows, int compared = -1);

}  // namespace d2d::client
