// SPDX-License-Identifier: GPL-3.0-or-later
// GameData::look_of: a character's 16 layer graphics and tints from what it
// wears (compcode::look, compcode::tints; the save's compcode::save_look).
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
// crossbow fix-up (FUN_0063d930) asks the weapon class FUN_0064f380 with
// mode -1, so the unit's own mode (FUN_00621190), and FUN_0064f060 answers
// (rules::unit_weapon_class): xbw for a usable crossbow in hand, but the
// class's hth in DT (0) and DD (0x11), so a dying or dead player's crossbow
// stays on RH alone (tools/emu/save_look.py). The codes and tints come
// from one pass in list order (compcode::save_look), as FUN_0063e510's.
// A player holding a States.txt gfxtype state (the wolf, the bear: a shapeshift
// sets unit +0xc8 bit 3) is asked as FUN_00645270 turns it (flag 1 keeps
// the mapped mode): gfxtype 1 a monster (type 1) of class gfxclass in the
// MonMode FUN_00645190 picks, which FUN_0064f060 answers MonStats2's BaseW
// except in DT and DD (0 and 0xc) without compositeDeath, hth too for a
// class with no row; gfxtype 2 a player of class gfxclass in the same mode
// (GameData::transformed_look; tools/emu/save_look.py, docs/research/re/save-look.md).
// ponytail: the sprite's weapon class is still the look bytes' (FUN_00504af0), not the form's.
auto GameData::look_of(const std::vector<d2d::d2s::Item>& items, std::span<const std::string_view> active_states,
                       d2d::compcode::LookTarget target, int player_class, int mode,
                       std::span<const std::string_view> shifted) const -> Appearance {
    const d2d::rules::WornItem* right = nullptr;
    const d2d::rules::WornItem* left = nullptr;
    bool crossbow = false;
    std::vector<d2d::rules::WornItem> rows;
    if (target == d2d::compcode::LookTarget::save) {
        rows = d2d::rules::worn_items(rules, items);
        right = d2d::rules::worn_by_component(rows, 5);
        left = d2d::rules::worn_by_component(rows, 6);
        const auto form = transformed_look(shifted, player_class, mode);
        if (form.type == 1) {
            const bool known = form.cls >= 0 && std::size_t(form.cls) < mon_npc.size() && !mon_npc[std::size_t(form.cls)].code.empty();
            const bool base = known && ((form.mode != 0 && form.mode != 0xc) || mon_npc[std::size_t(form.cls)].composite_death);
            crossbow = base && mon_npc[std::size_t(form.cls)].base_w == "xbw";
        } else
            crossbow = d2d::rules::unit_weapon_class(rules, items, form.cls, form.mode) == "xbw";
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
        worn.push_back({ item.slot, item.code, colour, hand, crossbow && hand == 5, item.ethereal });   // save_look's copy takes RH's
    }
    Appearance appearance;
    if (target == d2d::compcode::LookTarget::save) {
        const auto saved = d2d::compcode::save_look(comp, item_pieces, worn);
        std::copy(saved.codes.begin(), saved.codes.end(), appearance.begin());
        std::copy(saved.tints.begin(), saved.tints.end(), appearance.begin() + 16);
        return appearance;
    }
    const auto look = d2d::compcode::look(comp, item_pieces, worn, target), tints = d2d::compcode::tints(item_pieces, worn);
    std::copy(look.begin(), look.end(), appearance.begin());
    std::copy(tints.begin(), tints.end(), appearance.begin() + 16);
    appearance.ethereal = d2d::compcode::ethereal_layers(item_pieces, worn);
    return appearance;
}

}  // namespace d2d::game
