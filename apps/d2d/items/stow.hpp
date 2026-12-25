// SPDX-License-Identifier: GPL-3.0-or-later
// Send everything to the stash (a pad's hold): what stays in the bag. d2d's own.
#pragma once

#include <item_price.hpp>
#include <rules.hpp>

#include <algorithm>
#include <array>
#include <string>
#include <string_view>

namespace d2d::client {

// What works or is wanted from the bag itself: charms, potions, tomes and scrolls, keys, arrows and bolts,
// quest items and the Cube.
[[nodiscard]] inline bool stays_in_bag(const d2d::rules::Tables& tables, std::string_view code) {
    if (code == "box") return true;
    const auto base = tables.item_base.find(std::string(code));
    const auto info = tables.item_info.find(std::string(code));
    if (base == tables.item_base.end() || info == tables.item_info.end()) return true;
    static constexpr std::array<std::string_view, 7> kKept{ "char", "poti", "book", "scro", "key", "ques", "misl" };
    return base->second.quest != 0
        || std::ranges::any_of(kKept, [&](std::string_view type) { return d2d::rules::type_is(tables, info->second.type, type); });
}

}  // namespace d2d::client
