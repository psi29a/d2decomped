// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for loot.hpp: the drops, where they land and the ground they lie on.
#include "loot.hpp"

#include "ai/units.hpp"
#include "character.hpp"
#include "gamedata.hpp"
#include "inventory.hpp"
#include "item_text.hpp"
#include "level.hpp"
#include "spawning.hpp"

#include <colour_text.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <drops.hpp>
#include <item_gen.hpp>
#include <log.hpp>
#include <monster_ids.hpp>
#include <npc.hpp>
#include <per_level.hpp>
#include <quest.hpp>
#include <replenish.hpp>
#include <rules.hpp>
#include <uniques.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <optional>
#include <string>
#include <string_view>
#include <tuple>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::game {

auto Loot::enter(const Level* destination) -> void {
    if (destination == ground_level) return;
    if (ground_level) kept[ground_level] = std::move(ground);
    ground = std::move(kept[destination]);
    ground_level = destination;
}

auto Loot::drop(Monster& monster, d2d::rules::Rng& game_seed, std::uint32_t now_ms, int players, int nearby, int merc_find, int merc_gold) -> void {
    const int diff = character->header.active_difficulty();
    // Champions drop from TreasureClass2, uniques from 3, superuniques
    // from their SuperUniques TC (for the difficulty).
    const auto difficulty_index = std::size_t(std::clamp(diff, 0, 2));
    const auto& type_info = game_data->monsters.types[std::size_t(monster.type)];
    const std::string& treasure_class = monster.super >= 0 && std::size_t(monster.super) < game_data->superuniques.size() && !game_data->superuniques[std::size_t(monster.super)].treasure_classes[difficulty_index].empty()
                                ? game_data->superuniques[std::size_t(monster.super)].treasure_classes[difficulty_index]
                          : monster.boss == d2d::rules::Boss::champion && !type_info.tc_champion[difficulty_index].empty() ? type_info.tc_champion[difficulty_index]
                          : monster.boss == d2d::rules::Boss::unique && !type_info.tc_unique[difficulty_index].empty()     ? type_info.tc_unique[difficulty_index]
                                                                                               : type_info.diff[difficulty_index].treasure_class;
    // FUN_005a6600: TreasureClass4 while its quest isn't done (the player's
    // flags for the difficulty, FUN_00543520, bits 15, 1 and the checkpoint
    // by FUN_0065c310); then FUN_0055afa0 moves it on by the monster's level
    // past normal. A superunique's class is its row's (FUN_006556e0, +0x2c).
    const auto& quest_tc = type_info.tc_quest[difficulty_index];
    const auto& header = character->header;
    const bool quest_open = type_info.tc_quest_id && !quest_tc.empty() && !header.quest_flag(diff, type_info.tc_quest_id, 15)
                            && !header.quest_flag(diff, type_info.tc_quest_id, 1) && !header.quest_flag(diff, type_info.tc_quest_id, type_info.tc_quest_cp);
    const auto rolled = d2d::rules::tc_upgrade(game_data->rules, quest_open ? quest_tc : treasure_class, diff > 0 && !type_info.tc_fixed ? monster.stats.level : 0);
    // The killer's magic find (stat 80) and gold find (79) and its
    // owner's (FUN_005589a0, FUN_0058f0d0): the player's gear, + the
    // merc's for its kill (a pet has none); no 1.14d skill or state
    // gives either, the wisps' dance aside. Both read the unit's totals
    // (FUN_005585d0 / FUN_005589a0 -> FUN_00625500), so the gear's per-level
    // finds (239, 240: op 2) are in at the player's level.
    d2d::rules::StatSum gear{};
    for (const auto& prop : gear_props(*game_data, character->items))
        if (prop.stat >= 0 && std::size_t(prop.stat) < gear.size()) gear[std::size_t(prop.stat)] += prop.value;
    d2d::rules::add_per_level(gear, character->stats.get(d2d::d2s::kLevel));
    int magic_find = merc_find + int(gear[d2d::d2s::kMagicFind]), gold_find = merc_gold + int(gear[d2d::d2s::kGoldFind]);
    if (now_ms < blessed_until) magic_find += blessed_find;   // the wisps' dance (Fight::wisp_blessing)
    constexpr int kMost = 6;
    std::vector<d2d::rules::Drop> drops;
    // FUN_0055a6d0 counts the drop before FUN_005589a0 (0x55af4c): the
    // one that fills the count leaves without gold find. A Hell Bovine's
    // drops are flagged 1 (FUN_0055a550): the Cow King set (29) drops.
    // Each is put as it is rolled (FUN_0055a550 places it, FUN_00555da0, as
    // the roll makes it): a drop that finds no floor is not made, not
    // counted, and takes nothing off the game seed.
    d2d::rules::roll_drops(game_data->rules, rolled, monster.stats.level, monster.seed, drops, players, magic_find, kMost, 0, nearby, std::max(monster.players, 1),
                           [&](const d2d::rules::Drop& dropped, int made) {
                               return put(dropped, monster.unit.x, monster.unit.y, monster.stats.level, game_seed, now_ms,
                                          monster.type == d2d::rules::monster_ids::kHellBovine, made + 1 < kMost ? gold_find : 0);
                           });
}

auto Loot::find_landing(float x, float y, const Level* onto) const -> std::optional<Landing> {
    const Level* where = onto ? onto : level;
    if (where->walk.empty()) return Landing{ where, x, y };
    const auto rooms = automap_rooms(*game_data, *where, x, y);
    // The room holding subtile (at_x, at_y) of `where`, in act subtiles.
    const auto room_at = [&](int at_x, int at_y) -> const AutomapRoom* {
        const int act_x = where->world_x * 5 + at_x, act_y = where->world_y * 5 + at_y;
        for (const auto& room : rooms)
            if (room.level && act_x >= room.x * 5 && act_y >= room.y * 5 && act_x < (room.x + room.width) * 5 && act_y < (room.y + room.height) * 5) return &room;
        return nullptr;
    };
    const auto cell_flags = [&](int at_x, int at_y) {
        const auto* room = room_at(at_x, at_y);
        if (!room) return 0x27;
        const Level& holder = *room->level;
        const int local_x = at_x + (where->world_x - holder.world_x) * 5, local_y = at_y + (where->world_y - holder.world_y) * 5;
        const int width = holder.ds1.width() * 5;
        if (local_x < 0 || local_y < 0 || local_x >= width || std::size_t(local_y) * std::size_t(width) + std::size_t(local_x) >= holder.walk.size()) return 0x27;
        const int flags = (holder.walk[std::size_t(local_y) * std::size_t(width) + std::size_t(local_x)] & 0x01) | items_at(&holder, local_x, local_y);
        return &holder == level ? flags | units_at(local_x, local_y) : flags;
    };
    const auto placed = drop_place(game_data->field, int(std::floor(x * 5)), int(std::floor(y * 5)), cell_flags);
    if (!placed) return std::nullopt;
    const auto [spot_x, spot_y] = *placed;
    const auto* room = room_at(spot_x, spot_y);
    const Level* holder = room ? room->level : where;
    return Landing{ holder, (float(spot_x) + 0.5f) / 5 + float(where->world_x - holder->world_x), (float(spot_y) + 0.5f) / 5 + float(where->world_y - holder->world_y) };
}

auto Loot::drop_at(float x, float y, const Level* onto) const -> std::pair<float, float> {
    const Level* where = onto ? onto : level;
    const auto spot = landing(x, y, onto);
    return { spot.x + float(spot.level->world_x - where->world_x), spot.y + float(spot.level->world_y - where->world_y) };
}

auto Loot::place(d2d::d2s::Item item, float x, float y, std::uint32_t now_ms) -> void {
    GroundItem ground_item;
    std::tie(ground_item.x, ground_item.y) = level->nearest_free(x, y);
    ground_item.now_ms = now_ms;
    const auto label = item_label(*game_data, item, character->header.active_difficulty());   // the label keeps its colour's code
    ground_item.label = d2d::tbl::colour_code(label.colour) + label.text;
    ground_item.rgb = text_rgb(label.colour);
    ground_item.item = std::move(item);
    ground_item.item.location = d2d::d2s::item_location::kGround;
    land(std::move(ground_item), now_ms);
}

auto Loot::land(GroundItem ground_item, std::uint32_t now_ms, const Level* onto) -> void {
    if (const auto info = game_data->rules.item_info.find(ground_item.item.code);
        info == game_data->rules.item_info.end() || info->second.flippy.empty()) return;   // nothing to show on the ground
    number(ground_item);
    if (onto && onto != ground_level) { kept[onto].push_back(std::move(ground_item)); return; }
    cues.cue("item_flippy", now_ms, ground_item.x, ground_item.y);   // 0x4c18b0
    const auto [sound, frame] = flippy_sound(*game_data, ground_item.item);
    cues.cue(sound, now_ms + std::uint32_t(frame) * 40, ground_item.x, ground_item.y);
    ground.push_back(std::move(ground_item));
}

auto Loot::number(GroundItem& ground_item) -> void {
    if (ground_item.item.id < 0) ground_item.item.id = next_id++;
    ground_item.id = ground_item.item.id;
}

auto Loot::take(std::size_t index, std::uint32_t now_ms) -> void {
    using namespace d2d::d2s;
    auto& ground_item = ground[index];
    if (ground_item.item.code == "gld") {
        const auto room = [](const Character& who) { return std::max<std::int64_t>(who.stats.get(kLevel) * 10000 - who.stats.get(kGold), 0); };
        // Shared (FUN_00540900) unless a player owns it (FUN_0055c850): with
        // the party alive on the level, each other member gets pile /
        // members (to what their purse holds), the picker the rest; what
        // the picker's purse can't hold stays.
        std::int64_t pile = ground_item.gold;
        if (const auto& sharers = gold_sharers && ground_item.owner == 0 ? gold_sharers() : std::vector<Character*>{}; !sharers.empty()) {
            const std::int64_t share = pile / std::int64_t(sharers.size() + 1);
            for (Character* other : sharers) {
                // FUN_00540650: what of the share fits under the purse's cap; the rest stays in the pile.
                const auto given = std::min(share, room(*other));
                other->stats.values[kGold] += given;
                pile -= given;
            }
        }
        const auto taken = std::min(pile, room(*character));
        if (pile == ground_item.gold && taken <= 0) return;
        character->stats.values[kGold] += taken;
        cues.cue("item_gold", 0, player->x, player->y);
        if ((ground_item.gold = int(pile - taken)) > 0) { ground_item.label = std::to_string(ground_item.gold) + " Gold"; return; }
    } else {
        if (!may_take(ground_item.item)) { refuse(now_ms); return; }
        const auto& lay = game_data->inv_layout[std::size_t(std::max(character->character_class, 0))];
        const int boxes = game_data->belts[std::size_t(belt_index(*game_data, character->items))].boxes;
        const auto worn_by = wearer(*game_data, character->header.cls, character->items, character->stats);
        const auto taken = d2d::rules::pick_up(game_data->rules, character->items, ground_item.item, lay.cols ? lay.cols : 10, lay.rows ? lay.rows : 4, boxes,
                                               &worn_by, required_level(*game_data, ground_item.item, worn_by.cls));
        if (taken == d2d::rules::Pickup::kNoRoom) {
            static constexpr std::array<const char*, 7> kCantCarry{ "amazon_cantcarry_1", "sorceress_cantcarry_1", "necromancer_cantcarry_1",
                "paladin_cantcarry_1", "barbarian_cantcarry_1", "druid_cantcarry_1", "assassin_cant_carry" };
            d2d::log::info("no room for {}", ground_item.label);
            if (class_voice) class_voice(kCantCarry[std::size_t(std::clamp(character->character_class, 0, 6))], now_ms);
        }
        if (taken != d2d::rules::Pickup::kGone) return;
        settle_requirements(*game_data, *character);   // FUN_00563560 -> FUN_0055dbc0
        cues.cue("item_pickup", 0, player->x, player->y);
    }
    ground.erase(ground.begin() + std::ptrdiff_t(index));
}

// C->S 0x16 with its third word set (FUN_00548b00 case 4 -> FUN_0055cf50):
// nothing while the hand holds an item (FUN_0063c1e0); gold (item type 4,
// FUN_0062b400) to the purse (FUN_0055c850, take's); anything else to the
// cursor (mode 4, FUN_0063c180): no stacking, tome or belt, no auto-equip.
// The client's ground -> cursor (S->C 0x9c action 1, FUN_004c2650) plays
// no sound.
// Both pick-ups first ask may_take (FUN_0055cc90), which refuses with
// message 0x13 (impossible_1), as take's FUN_00563560 does.
void Loot::take_to_cursor(std::size_t index, std::optional<d2d::d2s::Item>& held, std::uint32_t now_ms) {
    if (held) return;
    if (!may_take(ground[index].item)) { refuse(now_ms); return; }
    if (ground[index].item.code == "gld") { take(index, now_ms); return; }
    held = std::move(ground[index].item);
    ground.erase(ground.begin() + std::ptrdiff_t(index));
}

// FUN_0055ca40: is an item like `item` among `carried` (an inventory's
// item list, the cursor's not on it: FUN_0063c180 doesn't link it), off
// page 1 (item data +0x45, FUN_00628250: the save's panel 2)? A unique
// with UniqueItems +0x2c & 4 (carry1; its record's first word is its
// row, FUN_006342b0) and the same row; or a quest item of the same Items
// +0x12a byte and the same code, or one of a pair that stand for each
// other: j34 / g34, bks / bkd, d33 / g33, hst / msf, hst / vip, and qf2
// with qf1, qhr, qey or qbr.
static bool carries_like(const GameData& game_data, const d2d::d2s::Item& item, const std::vector<d2d::d2s::Item>& carried) {
    const auto& rules = game_data.rules;
    const bool carry1 = item.quality == 7 && item.unique_id >= 0 && std::size_t(item.unique_id) < rules.uniques.size() && rules.uniques[std::size_t(item.unique_id)].carry1;
    const auto base = rules.item_base.find(item.code);
    const int quest = base == rules.item_base.end() ? 0 : base->second.quest;
    static constexpr std::pair<std::string_view, std::string_view> kPairs[] = {
        { "j34", "g34" }, { "bks", "bkd" }, { "d33", "g33" }, { "hst", "msf" }, { "hst", "vip" }, { "qf2", "qf1" }, { "qf2", "qhr" }, { "qf2", "qey" }, { "qf2", "qbr" },
    };
    const auto paired = [](std::string_view one, std::string_view other) {   // FUN_0055ca00: a pair in either order
        return one == other || std::ranges::any_of(kPairs, [&](const auto& pair) {
            return (pair.first == one && pair.second == other) || (pair.first == other && pair.second == one); });
    };
    for (const auto& had : carried) {
        if (had.panel == 2) continue;                                    // page 1
        if (carry1 && had.quality == 7 && had.unique_id == item.unique_id) return true;
        if (quest == 0) continue;
        if (const auto had_base = rules.item_base.find(had.code); had_base != rules.item_base.end() && had_base->second.quest == quest && paired(item.code, had.code))
            return true;
    }
    return false;
}

// FUN_0055cc90, by the item's Items +0x12a quest byte and code, on the
// picker's quest flags for the difficulty (FUN_0065c310 on player data
// +0x10 + difficulty x 4):
// - any item: a carry1 unique the picker carries one of (FUN_0055ca40) no;
// - a quest item, by code: ass (Book of Skill) wants quest 9 bit 5; j34 no
//   with quest 20 bit 0; xyz wants quest 20 bit 5; g33 no with quest 19
//   bit 7 or bit 8; tr2 wants quest 37 bit 8 and not its bit 7;
// - by byte: 10 no with quest 10 bit 0 but box; 5 no with quest 4 bit 0
//   but leg; 4, 17, 18, 25 no with quest 3, 18, 19, 27 bit 0 (the table at
//   0x731fec: a quest, then its byte);
// - then one like it in the inventory (FUN_0055ca40), or in one of the
//   picker's corpses (inventory +0x34's list, FUN_0063d570), no.
auto Loot::may_take(const d2d::d2s::Item& item) const -> bool {
    if (!character) return true;
    const auto& carried_items = character->items;
    const std::vector<const std::vector<d2d::d2s::Item>*> corpses = corpse_items ? corpse_items() : std::vector<const std::vector<d2d::d2s::Item>*>{};
    const auto& rules = game_data->rules;
    if (item.quality == 7 && item.unique_id >= 0 && std::size_t(item.unique_id) < rules.uniques.size() && rules.uniques[std::size_t(item.unique_id)].carry1
        && carries_like(*game_data, item, carried_items))
        return false;
    const auto base = rules.item_base.find(item.code);
    const int quest = base == rules.item_base.end() ? 0 : base->second.quest;
    if (quest == 0) return true;
    const auto& bits = character->header.quests[std::size_t(std::clamp(character->header.active_difficulty(), 0, 2))];
    const auto bit = [&](int quest_id, int which) { return d2d::rules::quest::bit(bits, quest_id, which); };
    if (item.code == "ass" && !bit(9, 5)) return false;
    if (item.code == "j34" && bit(20, 0)) return false;
    if (item.code == "xyz" && !bit(20, 5)) return false;
    if (item.code == "g33" && (bit(19, 7) || bit(19, 8))) return false;
    if (item.code == "tr2" && (!bit(37, 8) || bit(37, 7))) return false;
    if (quest == 10) {
        if (bit(10, 0) && item.code != "box") return false;
    } else if (quest == 5) {
        if (bit(4, 0) && item.code != "leg") return false;
    } else {
        static constexpr std::pair<int, int> kDone[] = { { 3, 4 }, { 18, 17 }, { 19, 18 }, { 27, 25 } };   // 0x731fec: quest, byte
        for (const auto& [quest_id, byte] : kDone)
            if (quest == byte && bit(quest_id, 0)) return false;
    }
    if (carries_like(*game_data, item, carried_items)) return false;
    return std::ranges::none_of(corpses, [&](const std::vector<d2d::d2s::Item>* held) { return !held->empty() && carries_like(*game_data, item, *held); });
}

// Message 0x13 (FUN_00553380): the class's impossible_1.
auto Loot::refuse(std::uint32_t now_ms) const -> void {
    static constexpr std::array<const char*, 7> kImpossible{ "amazon_impossible_1", "sorceress_impossible_1", "necromancer_impossible_1",
        "paladin_impossible_1", "barbarian_impossible_1", "druid_impossible_1", "assassin_impossible_1" };
    if (class_voice) class_voice(kImpossible[std::size_t(std::clamp(character->character_class, 0, 6))], now_ms);
}

int Loot::index_of(int id) const {
    const auto found = std::ranges::find(ground, id, &GroundItem::id);
    return found == ground.end() ? -1 : int(found - ground.begin());
}

bool Loot::put(const d2d::rules::Drop& dropped, float x, float y, int ilvl, d2d::rules::Rng& game_seed, std::uint32_t now_ms, bool bovine,
         int gold_find, const Level* onto) {
    {
        GroundItem ground_item;
        const auto found = find_landing(x, y, onto);
        if (!found) return false;
        const auto& spot = *found;
        ground_item.x = spot.x;
        ground_item.y = spot.y;
        const Level* lands_on = spot.level == (onto ? onto : level) ? onto : spot.level;   // a neighbour's room: its floor
        ground_item.now_ms = now_ms;
        if (dropped.code == "gld") {
            ground_item.item.code = "gld";
            d2d::rules::Rng unit_seed{ game_seed.next() };
            game_seed.next();
            ground_item.gold = dropped.gold ? dropped.gold : d2d::rules::gold_amount(ilvl, dropped.mul, unit_seed) * (100 + gold_find) / 100;
            ground_item.label = std::to_string(ground_item.gold) + " Gold";
        } else {
            d2d::rules::Rng unit_seed{ game_seed.next() }, item_seed{ game_seed.next() };
            // FUN_00557450 rolls the quality (FUN_00556f60) before it takes the asked one: an
            // expansion item's asked quality draws nothing, a classic one's roll draws all the same.
            const bool classic = !character->header.expansion();
            const int rolled = dropped.quality && !classic ? 0 : d2d::rules::stand_quality(game_data->rules, dropped.code, ilvl, item_seed, classic);
            const int quality = dropped.quality ? dropped.quality : rolled;
            ground_item.item = d2d::rules::generate_item(game_data->rules, dropped.code, ilvl, quality, item_seed, &unit_seed, &found_uniques, bovine,
                                                        character->header.active_difficulty(), dropped.special, classic);
            ground_item.item.identified = quality <= 3;
            d2d::rules::replenish_arm(game_data->rules, ground_item.item);   // FUN_00558d90's end (0x559117, 0x559120)
            const auto label = item_label(*game_data, ground_item.item, character->header.active_difficulty());
            ground_item.label = d2d::tbl::colour_code(label.colour) + label.text;
            ground_item.rgb = text_rgb(label.colour);
        }
        land(std::move(ground_item), now_ms, lands_on);
    }
    return true;
}

auto Loot::landing(float x, float y, const Level* onto) const -> Landing {
    return find_landing(x, y, onto).value_or(Landing{ onto ? onto : level, x, y });
}

int Loot::units_at(int at_x, int at_y) const {
    if (!standing) return 0;
    const float cell_x = (float(at_x) + 0.5f) / 5, cell_y = (float(at_y) + 0.5f) / 5;
    static constexpr UnitShape kBit1000{ 0, 0, 0x1000 };
    static constexpr UnitShape kBit2000{ 0, 0, 0x2000 };
    int bits = 0;
    if (standing->at(cell_x, cell_y, kBit1000, nullptr)) bits |= 0x1000;
    if (standing->at(cell_x, cell_y, kBit2000, nullptr)) bits |= 0x2000;
    return bits;
}

int Loot::items_at(const Level* where, int at_x, int at_y) const {
    const auto kept_floor = kept.find(where);
    if (where != ground_level && kept_floor == kept.end()) return 0;
    const auto& lying_items = where == ground_level ? ground : kept_floor->second;
    return std::ranges::any_of(lying_items, [&](const GroundItem& lying) { return int(std::floor(lying.x * 5)) == at_x && int(std::floor(lying.y * 5)) == at_y; }) ? 0x200 : 0;
}

}  // namespace d2d::game
