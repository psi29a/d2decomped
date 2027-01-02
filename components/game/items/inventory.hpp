// SPDX-License-Identifier: GPL-3.0-or-later
// The character's items as the rules move them: what an equip check
// sees, the belt in use, a held item put away, a vendor's store.
#pragma once

#include "character.hpp"
#include "gamedata.hpp"

#include <d2s_items.hpp>
#include <hotkey.hpp>
#include <rules.hpp>
#include <vendor.hpp>
#include <wear.hpp>

#include <optional>
#include <vector>

namespace d2d::game {

using d2d::rules::Store;

// The strength, dexterity and level an equip check sees: base stats plus
// what the gear adds (gear_props; stats 0 strength, 2 dexterity).
d2d::rules::Wearer wearer(const GameData& game_data, int save_cls, const std::vector<d2d::d2s::Item>& items, const d2d::d2s::Stats& stats);

// FUN_0055dbc0 on the character's worn gear (rules::settle_requirements),
// with the strength, dexterity and level an equip check sees. ItemMode.cpp's
// server moves end with it (a hand's item off or on, a break, a mend, a
// swap, into the inventory, a pickup, a stack refill, the corpse), and so
// does a join (FUN_0052d440 -> FUN_0055df00).
void settle_requirements(const GameData& game_data, Character& character);

// An item just identified: an inventory charm that now meets its
// requirements has its stats on at once, not at the next item move.
void charm_identified(const GameData& game_data, Character& character, d2d::d2s::Item& item);

// A save's places as the ids of the items in them, and back by the order the save writes (rules::save_order: game.exe
// counts them in the live list, so a weapon in hand can throw its own out, bugs.md).
d2d::d2s::SkillPlaces places_to_ids(const d2d::d2s::SkillPlaces& places, const std::vector<d2d::d2s::Item>& items);
d2d::d2s::SkillPlaces ids_to_places(const d2d::d2s::SkillPlaces& ids, const std::vector<d2d::d2s::Item>& written);

// Puts `held` in the first free spot of the class's inventory grid: false with no room, `held` kept.
bool stow_in_bags(const GameData& game_data, int cls, std::vector<d2d::d2s::Item>& items, std::optional<d2d::d2s::Item>& held);

// Puts a held item back when the game is left: in the bags, else it's kept as d2s location 4 (on the cursor) so it isn't lost.
void stow_held(const GameData& game_data, int cls, std::vector<d2d::d2s::Item>& items, std::optional<d2d::d2s::Item>& held);

// The equipped belt's belts.txt index (armor.txt `belt`, FUN_00621ed0), 2
// ("default": one row) without one — as the popup code picks it (0x49906b).
int belt_index(const GameData& game_data, const std::vector<d2d::d2s::Item>& items);

// The store for world NPC npc as game.exe fills it (FUN_00576980,
// rules::store_fill): the asks on the proxy seed, each item made off the
// game seed (rules::make_store_item), put on its type's page (ItemTypes
// StorePage: FUN_0062e880; weapons spill onto page 2), one that has no page
// or no room failing (FUN_00560200's spot: rules::free_spot, a store's
// first fit). The permanent items stay buyable.
Store open_store(const GameData& game_data, const Level& level, int npc, int act, int difficulty, int clvl, bool expansion,
                        d2d::rules::Rng& proxy, d2d::rules::Rng& game, std::vector<bool>* found_uniques);

}  // namespace d2d::game
