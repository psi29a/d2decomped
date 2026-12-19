// SPDX-License-Identifier: GPL-3.0-or-later
// GameData::look_of: a character's 16 layer graphics and tints from what it
// wears (compcode::look, compcode::tints).
#include "gamedata.hpp"

#include <compcode.hpp>
#include <d2s_items.hpp>
#include <hand_pick.hpp>

#include <algorithm>
#include <cstddef>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::game {

// The save's look (FUN_0063e510 -> FUN_0063da70 for a head, hand or left-
// hand item) puts the item FUN_0063c050 names for component 5 on RH and
// the one for 6 on LH, whichever cell holds it: a one-hand weapon by
// whether it's the wielded one, anything else by its component. Its
// crossbow fix-up (FUN_0063d930) asks the weapon class FUN_0064f380 ->
// FUN_0064f060, which for a player is that of the right hand's item when
// it's usable and component 5 or 6, else the left hand's usable item when
// it's component 5 or 6: xbw only for a crossbow.
// ponytail: FUN_0064f060 answers hth in the death modes (0 and 0x11), so a
// dead player's crossbow stays on RH alone; d2d doesn't pass the mode.
// ponytail: FUN_0063e510 runs FUN_0063da70 in inventory-list order, and a
// FUN_0063d900 miss (0) clears that layer's tint too; compcode::tints
// doesn't follow either (no 1.14d hand item is unlisted).
auto GameData::look_of(const std::vector<d2d::d2s::Item>& items, std::span<const std::string_view> active_states,
                       d2d::compcode::LookTarget target) const -> Appearance {
    const d2d::rules::WornItem* right = nullptr;
    const d2d::rules::WornItem* left = nullptr;
    int crossbow = -1;
    std::vector<d2d::rules::WornItem> rows;
    if (target == d2d::compcode::LookTarget::save) {
        rows = d2d::rules::worn_items(rules, items);
        right = d2d::rules::worn_by_component(rows, 5);
        left = d2d::rules::worn_by_component(rows, 6);
        const auto in_hand = [&](int cell) -> const d2d::rules::WornItem* {
            const auto found = std::ranges::find(rows, cell, &d2d::rules::WornItem::cell);
            return found != rows.end() && found->usable ? &*found : nullptr;
        };
        const auto* pick = in_hand(d2d::d2s::body_location::kRightArm);
        if (!pick || (pick->component != 5 && pick->component != 6)) pick = in_hand(d2d::d2s::body_location::kLeftArm);
        if (pick && (pick->component == 5 || pick->component == 6) && pick->class_key == 7) crossbow = pick->index;
    }
    std::vector<d2d::compcode::Worn> worn;
    for (std::size_t index = 0; index < items.size(); ++index) {
        const auto& item = items[index];
        if (item.location != d2d::d2s::item_location::kEquipped) continue;
        int colour = item_colours.of(item.quality, item.unique_id, item.set_id, item.prefix, item.suffix, item.affixes, item.class_affix,
                                     item.socketed && !item.socketed_items.empty() ? item.socketed_items[0].code : std::string{});
        if (const auto piece = item_pieces.find(item.code); piece != item_pieces.end() && item_types)
            for (const auto name : active_states)
                if (const auto state = states.find(std::string(name)); state != states.end() && state->second.item_colour >= 0) {
                    const int want = item_types->index(state->second.item_type);
                    if (item_types->isa(item_types->index(piece->second.type), want) || item_types->isa(item_types->index(piece->second.type2), want)) {
                        colour = state->second.item_colour;
                        break;
                    }
                }
        const int hand = right && right->index == int(index) ? 5 : left && left->index == int(index) ? 6 : 0;
        worn.push_back({ item.slot, item.code, colour, hand, crossbow == int(index) });
    }
    const auto look = d2d::compcode::look(comp, item_pieces, worn, target), tints = d2d::compcode::tints(item_pieces, worn);
    Appearance appearance;
    std::copy(look.begin(), look.end(), appearance.begin());
    std::copy(tints.begin(), tints.end(), appearance.begin() + 16);
    return appearance;
}

}  // namespace d2d::game
