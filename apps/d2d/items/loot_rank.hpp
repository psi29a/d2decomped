// SPDX-License-Identifier: GPL-3.0-or-later
// The order of a pad's loot list: what's likeliest wanted first. d2d's own.
#pragma once

#include <item_text.hpp>
#include <rules.hpp>

#include <array>
#include <cstdint>
#include <string>
#include <string_view>

namespace d2d::client {

// A ground item's quality, by its label's colour: a local game's view carries no other (components/game/replication.cpp).
[[nodiscard]] inline int shown_quality(const std::array<std::uint8_t, 3>& rgb) {
    using d2d::game::text_rgb;
    if (rgb == text_rgb(d2d::game::kTextBlue)) return 4;
    if (rgb == text_rgb(d2d::game::kTextGreen)) return 5;
    if (rgb == text_rgb(d2d::game::kTextYellow)) return 6;
    if (rgb == text_rgb(d2d::game::kTextGold)) return 7;         // a quest item's too
    if (rgb == text_rgb(d2d::game::kTextOrange)) return 8;       // a rune's too
    return 2;
}

// A unique lying there, not a quest item.
[[nodiscard]] inline bool shown_unique(const d2d::rules::Tables& tables, std::string_view code, const std::array<std::uint8_t, 3>& rgb) {
    const auto row = tables.item_base.find(std::string(code));
    return shown_quality(rgb) == 7 && row != tables.item_base.end() && row->second.quest == 0;
}

// By quality (2 white or grey, 4 magic, 5 set, 6 rare, 7 unique, 8 crafted), quest items above all; a rune by its
// level (a high one with the uniques, a low one under the magic items); potions and scrolls before gold, arrows last.
[[nodiscard]] inline int loot_rank(const d2d::rules::Tables& tables, std::string_view code, int quality, bool gold) {
    if (gold) return 5;
    const auto row = tables.item_base.find(std::string(code));
    const auto look = tables.item_info.find(std::string(code));
    if (row == tables.item_base.end() || look == tables.item_info.end()) return 0;
    const auto& base = row->second;
    const auto& type = look->second.type;
    if (base.quest != 0) return 200;
    if (type == "rune") return 35 + base.level;                 // El 46 .. Zod 104
    switch (quality) {
        case 7: return 110;
        case 5: return 100;
        case 6: case 8: return 90;
        case 4: return 50;
        default: break;
    }
    if (type.starts_with("gem")) return 40;
    if (tables.potions.contains(std::string(code))) return 10;
    if (type == "bowq" || type == "xboq") return 1;
    return 20;
}

}  // namespace d2d::client
