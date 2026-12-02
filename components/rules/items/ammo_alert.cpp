// SPDX-License-Identifier: GPL-3.0-or-later
#include "ammo_alert.hpp"

#include "cube.hpp"
#include "rules.hpp"

#include <d2s_items.hpp>

#include <algorithm>
#include <array>
#include <cstdint>
#include <span>
#include <vector>

namespace d2d::rules {

namespace {

// 0x722380 (five rows of five dwords, the count at 0x7223e4): an Items
// qntwarning, its first Invwarn frame, and the most a total may be for
// that frame, the next and the one after.
struct WarningRow {
    int warning, frame;
    std::uint32_t low, lower, lowest;
};
constexpr std::array<WarningRow, 5> kWarnings{ {
    { 1, 0, 50, 25, 10 },    // arrows, bolts
    { 2, 3, 15, 10, 5 },     // javelins
    { 3, 6, 5, 4, 2 },       // throwing potions
    { 4, 9, 15, 10, 5 },     // throwing knives
    { 5, 12, 5, 4, 2 },      // throwing axes
} };
constexpr int kMismatchFrame = 2;   // 0x497e7b: the empty quiver's

}  // namespace

// The leaves FUN_00497e00 asks: FUN_0062e6f0 (ItemTypes +0xc, Shoots),
// FUN_00629bb0(other, it), FUN_00629800 (Items +0x136), stat 0x46,
// FUN_0062a0f0 (quality 4..9) and Items +0x80 (the code).
AmmoHand ammo_hand(const Tables& tables, const d2d::d2s::Item* item, const d2d::d2s::Item* other) {
    AmmoHand hand;
    if (!item) return hand;
    hand.item = true;
    hand.code = item->code;
    if (const auto info = tables.item_info.find(item->code); info != tables.item_info.end())
        if (const auto kind = tables.types.find(info->second.type); kind != tables.types.end() && !kind->second.shoots.empty()) {
            hand.shoots = true;
            hand.fits = other && item_of_type(tables, other->code, kind->second.shoots);
        }
    if (const auto base = tables.item_base.find(item->code); base != tables.item_base.end()) hand.warning = base->second.qnt_warning;
    hand.quantity = std::max(item->quantity, 0);
    hand.magic = int(item->quality) >= 4 && int(item->quality) <= 9;
    return hand;
}

// FUN_0063b2c0 / FUN_0063dfa0's walk; the page is item data +0x45
// (FUN_00628250): 0 the inventory, 0xff once worn (FUN_00562a30).
std::vector<AmmoStack> ammo_stacks(std::span<const d2d::d2s::Item> items) {
    std::vector<AmmoStack> stacks;
    for (const auto& item : items) {
        const bool packed = item.location == d2d::d2s::item_location::kStored && item.panel == d2d::d2s::item_panel::kInventory;
        stacks.push_back({ packed ? 0 : 0xff, std::max(item.quantity, 0), item.code });
    }
    return stacks;
}

// FUN_00497e00 (only caller FUN_00456ee0, right after the durability
// alerts and under their gate). First the mismatch: either hand's item
// shoots and the other hand is empty or not of that type (0x497e33..0x497e82,
// one icon). Then slots 4 and 5 (0x722374, count 0x72237c): an item with a
// qntwarning takes its row's frame by its quantity, plus, unless it is magic
// or better, the inventory page's stacks of its code (0x497f12..0x497f76);
// the total is compared unsigned (0x497f79: ja).
// FUN_00497c50 (the frame): x width - 0x37 (0x71146c) less 0x28 for each of
// the six columns at 0x7befb4 taken this frame, bottom 0x9b; with the automap
// up (FUN_004538d0(10)) 0xb9, 0xe4 when FUN_0047a560 finds a player hostile
// to us. Colour -1, mode 5. At most three draw (the mismatch, one a hand).
std::vector<AmmoIcon> ammo_icons(const std::array<AmmoHand, 2>& hands, std::span<const AmmoStack> stacks, int screen_width, bool automap, bool hostile) {
    std::vector<AmmoIcon> icons;
    int bottom = automap && hostile ? 0xc6 : 0x9b;
    if (automap) bottom += 0x1e;
    const auto draw = [&](int frame) { icons.push_back({ frame, screen_width - 0x37 - 0x28 * int(icons.size()), bottom }); };
    const auto unfit = [](const AmmoHand& hand, const AmmoHand& other) { return hand.item && hand.shoots && (!other.item || !hand.fits); };
    if (unfit(hands[0], hands[1]) || unfit(hands[1], hands[0])) draw(kMismatchFrame);
    for (const auto& hand : hands) {
        const auto row = std::ranges::find(kWarnings, hand.warning, &WarningRow::warning);
        if (!hand.item || row == kWarnings.end()) continue;
        auto total = std::uint32_t(hand.quantity);
        if (!hand.magic)
            for (const auto& stack : stacks)
                if (stack.page == 0 && stack.code == hand.code) total += std::uint32_t(stack.quantity);
        if (total <= row->lowest) draw(row->frame + 2);
        else if (total <= row->lower) draw(row->frame + 1);
        else if (total <= row->low) draw(row->frame);
    }
    return icons;
}

}  // namespace d2d::rules
