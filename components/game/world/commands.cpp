// SPDX-License-Identifier: GPL-3.0-or-later
// The World (world.hpp): the commands players send. The rest is in this directory.
#include "world.hpp"

#include "ai.hpp"
#include "character.hpp"
#include "cues.hpp"
#include "effect_policy.hpp"
#include "fight.hpp"
#include "gamedata.hpp"
#include "inventory.hpp"
#include "item_text.hpp"
#include "level.hpp"
#include "log.hpp"
#include "npc.hpp"
#include "npc_menu.hpp"
#include "protocol.hpp"

#include <act1/andariel.hpp>
#include <act1/cain.hpp>
#include <act1/tools.hpp>
#include <act1/tower.hpp>
#include <act2/arcane.hpp>
#include <act2/radament.hpp>
#include <act2/seven_tombs.hpp>
#include <act3/golden_bird.hpp>
#include <act5/betrayal.hpp>
#include <act5/prison.hpp>
#include <act5/siege.hpp>
#include <belt_column.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <hire.hpp>
#include <hostile_toggle.hpp>
#include <item_events.hpp>
#include <item_gen.hpp>
#include <item_price.hpp>
#include <level_ids.hpp>
#include <merc.hpp>
#include <monster_ids.hpp>
#include <object_ids.hpp>
#include <player_relations.hpp>
#include <points.hpp>
#include <quest.hpp>
#include <replenish.hpp>
#include <rules.hpp>
#include <set_list.hpp>
#include <skills.hpp>
#include <sound_ids.hpp>
#include <text_units.hpp>
#include <tome_count.hpp>
#include <town_intros.hpp>
#include <town_npcs.hpp>
#include <vendor.hpp>
#include <waypoint_refusal.hpp>
#include <wear.hpp>
#include <world/events.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <ctime>
#include <format>
#include <limits>
#include <memory>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <variant>
#include <vector>

namespace d2d::game {

namespace {

// The requirements pass's last loop on the merc (FUN_0055dbc0, unit flag 0x200) for its hooks: each worn set
// piece, neither broken nor flagged, off (FUN_0055c730, the keys only it kept up go) and on again (FUN_0055c2c0),
// in body slot order, so they are filed anew, last.
void merc_set_pass(const GameData& game_data, std::vector<d2d::d2s::Item>& items, d2d::rules::HookFiling& filed) {
    d2d::rules::restamp_worn_sets(items);
    for (int slot = d2d::d2s::body_location::kFirst; slot <= d2d::d2s::body_location::kLast; ++slot)
        for (std::size_t at = 0; at < items.size(); ++at) {
            const auto& piece = items[at];
            if (piece.location != d2d::d2s::item_location::kEquipped || piece.slot != slot || piece.quality != 5 || (piece.flags & 0x4100u) != 0) continue;
            auto without = items;
            without.erase(without.begin() + std::ptrdiff_t(at));
            d2d::rules::file_hooks(gear_hung_props(game_data, without), filed);
            d2d::rules::file_hooks(gear_hung_props(game_data, items), filed);
        }
}

// The merc's whole-inventory relink (FUN_0055f500; on a revive FUN_00577470, the same walk): each item's list off (FUN_006277f0) and on again
// (FUN_00627910) in inventory order, which is `items`'; the list holds its gems, so an item's keys file as one.
void relink_merc(const GameData& game_data, const std::vector<d2d::d2s::Item>& items, d2d::rules::HookFiling& filed) {
    auto props = gear_hung_props(game_data, items);
    d2d::rules::file_hooks(props, filed);
    for (auto& given : props)
        if (given.item >= 0) given.hung = std::uint64_t(std::ranges::find(items, given.item, &d2d::d2s::Item::id) - items.begin());
    d2d::rules::relink_hooks(props, filed);
}

// A right skill set (FUN_005701b0, from C->S 0x3c's FUN_0054be70 and the
// weapon switch): any but skill 5 (Left Hand Swing) clears state 0x55
// (nomanaregen, 0x5701db), the one Prayer's paid pulses set. An aura's first pulse is then the next on
// its perdelay's grid (FUN_0056ff10 -> FUN_0056cda0), not one at once: the state alone is on till then. An
// `immediate` row also casts at once; those (do 65's) have no pulse but their state, which d2d shows at once.
constexpr int kLeftHandSwing = 5;
void right_skill_set(Fight& fight, Fight::Hero& hero, int skill, std::uint32_t now_ms) {
    if (skill == kLeftHandSwing) return;
    hero.no_mana_regen = false;
    const auto* row = fight.game_data->skills.get(skill);
    const int lvl = fight.skill_level ? fight.skill_level(skill) : 1;
    if (row && row->aura && lvl > 0) hero.aura_next = fight.aura_due(*row, lvl, now_ms);
}

// Where a waypoint brings a player on `destination`, cells: its waypoint preset's tile + 3 subtiles (FUN_0066ad80,
// for spawn index 0xd and 0 alike, FUN_0066b2b0); the map's centre if d2d found none.
auto waypoint_arrival(const GameData& game_data, const Level& destination) -> std::pair<float, float> {
    const auto on_preset = [](float cells_x, float cells_y) { return std::pair{ std::floor(cells_x) + 0.6f, std::floor(cells_y) + 0.6f }; };
    const auto& subclass = game_data.obj_subclass;
    const auto unit = std::ranges::find_if(destination.units, [&](const auto& preset) {
        return preset.type == d2d::rules::unit_type::kObject && preset.id >= 0 && std::size_t(preset.id) < subclass.size()
            && (subclass[std::size_t(preset.id)] & d2d::rules::object_ids::kSubclassWaypoint);
    });
    if (unit != destination.units.end()) return on_preset((float(unit->x) + 0.5f) / 5, (float(unit->y) + 0.5f) / 5);
    // The camp keeps no preset units: its objects stand from the load (load_npcs).
    const auto made = std::ranges::find(destination.npcs, d2d::rules::operate_fn::kWaypoint, &Npc::operate_fn);
    if (made != destination.npcs.end()) return on_preset(made->x, made->y);
    return { float(destination.ds1.width()) / 2, float(destination.ds1.height()) / 2 };
}

}  // namespace

// FUN_005a5e50 after C->S 0x5d action 4 has resolved both player units.
// FUN_005a5dc0 makes the declarer hostile both ways with the target, or with
// every level-9+ member of the target's party. FUN_005a5d20 removes the
// declarer when both players were in that party (its members told, type 9).
// FUN_00535430 closes the declarer's town-portal pair before the party
// comparison. The notices are 0x5a event 7: type 3 to each one made hostile
// (FUN_005a5dc0, 0x5a5e0a), type 4 to the other when cleared; on cooldown,
// voice event 0x13 (FUN_00553380, 0x5a5f2c) and 0x5a 0x10 (FUN_00566d90,
// 0x5a5f37) to the declarer.
auto World::toggle_hostility(Player& other, std::uint32_t requested, std::uint32_t now_ms) -> d2d::rules::HostileToggle {
    const Level* const actor_level = level_of(*actor);
    const int self_level = int(actor->character.stats.get(d2d::d2s::kLevel));
    const int other_level = int(other.character.stats.get(d2d::d2s::kLevel));
    const auto result = d2d::rules::hostile_toggle({
        .in_room = actor_level != nullptr,
        .room_level_id = actor_level ? actor_level->id : 0,
        .self_level = self_level,
        .other_level = other_level,
        .other_level_again = other_level,
        .hostile = actor->relations.get(actor->id, other.id, d2d::rules::kRelationHostile) != 0,
        .pair_stamp = actor->relations.hostile_stamp(actor->id, other.id),
        .now = now_ms,
        .requested = requested,
    });
    if (result == d2d::rules::HostileToggle::kViolation) return result;

    actor->relations.add(actor->id, other.id, other.party >= 0);
    other.relations.add(other.id, actor->id, actor->party >= 0);
    if (result == d2d::rules::HostileToggle::kCleared) {
        actor->relations.set(actor->id, other.id, d2d::rules::kRelationHostile, false);
        other.events.push_back(ev::Message{ ev::Message::party, actor->character.name, {}, 4 });   // FUN_005a5690 type 4, to the other
        return result;
    }
    if (result == d2d::rules::HostileToggle::kCoolingDown) {
        fight.impossible(now_ms);                                                                  // FUN_00553380(declarer, 0x13, declarer)
        actor->events.push_back(ev::Message{ ev::Message::hostile_cooldown });                     // FUN_00566d90(declarer, 0x10, nullptr)
        return result;
    }
    if (result != d2d::rules::HostileToggle::kDeclared) return result;

    actor->relations.hostile_stamp(actor->id, other.id, now_ms + d2d::rules::kHostilePairCooldownMs);
    actor->declare_hostile(now_ms);
    const auto set_both = [&](Player& member) {
        actor->relations.add(actor->id, member.id, member.party >= 0);
        member.relations.add(member.id, actor->id, actor->party >= 0);
        actor->relations.set(actor->id, member.id, d2d::rules::kRelationHostile, true);
        member.relations.set(member.id, actor->id, d2d::rules::kRelationHostile, true);
        member.events.push_back(ev::Message{ ev::Message::party, actor->character.name, {}, 3 });   // type 3, to each made hostile
    };
    if (other.party < 0) {
        set_both(other);
    } else {
        const auto party_member = [&](Player& member) {
            if (&member != actor && member.party == other.party
                && member.character.stats.get(d2d::d2s::kLevel) >= d2d::rules::kHostileMinLevel) set_both(member);   // 0x5a5d50, 0x5a60e0
        };
        each_player_anywhere(party_member);
    }
    close_portal_pair(actor->portal_pair);
    if (same_party(*actor, other)) party_action(other, 9, 0, now_ms);   // FUN_005a5d20, as the leave button
    return result;
}

// A belt put on or taken off: what the boxes it lacks held, to the
// inventory or the floor (rules::spill_belt, FUN_005608c0).
// FUN_005608c0: each spilt item out (FUN_0055c6e0), then in again where it
// lands in the bags (FUN_0055c270; not on the floor).
auto World::spill_belt(std::uint32_t now_ms) -> void {
        const auto& layout = game_data->inv_layout[std::size_t(actor->character.header.cls)];
        const int boxes = game_data->belts[std::size_t(belt_index(*game_data, actor->character.items))].boxes;
        std::vector<d2d::d2s::Item> spilt;
        for (int box = std::max(boxes, 0); box < 16; ++box)
            if (const auto found = std::ranges::find_if(actor->character.items, [&](const d2d::d2s::Item& item) { return item.location == d2d::d2s::item_location::kBelt && item.column == box; });
                found != actor->character.items.end())
                spilt.push_back(*found);
        auto dropped = d2d::rules::spill_belt(game_data->rules, actor->character.items, boxes, layout.cols, layout.rows);
        for (const auto& item : spilt) {
            tome_remove(item);
            if (const auto kept = std::ranges::find(actor->character.items, item.id, &d2d::d2s::Item::id); kept != actor->character.items.end()) tome_add(*kept);
        }
        if (!dropped.empty()) loot.enter(level);
        for (auto& item : dropped) loot.place(std::move(item), actor->player.x, actor->player.y, now_ms);
    }

// After a change of gear (FUN_0055c5c0: a mend, an item on or off a body
// slot, a weapon switch): each hand skill fits what the hands hold now.

// FUN_0055c5c0, each hand in turn: the left skill by the wielded weapon, the
// right by the other hand's (FUN_0055c470: slot 5's when the wielded is slot
// 4's, else slot 4's; a weapon, ItemTypes weap). A hand holding a throwing
// weapon that isn't a melee one (ItemTypes thro, not mele: a throwing potion)
// takes Throw (skill 2, FUN_005701b0) unless its skill is already a throw
// (FUN_0055c560: itypea1 a thro, range rng, usable), keeping the old one
// (FUN_00622f10 / FUN_00622ea0). A hand skill then refused (FUN_00647960
// status 2 or 7) takes the kept one back when that one isn't refused
// (FUN_0055c4f0, which reads it with FUN_00623060 right / FUN_006230c0 left). d2d's hand skills are ids: the kept entry's owner item
// (+0x7c / +0x78) is the charged entry the cast reads (Fight::ask).
// 0x55c4d0: usable: not status 2 or 7.
auto World::hand_skills(std::uint32_t now_ms) -> void {
        constexpr int kThrow = 2;
        const auto& tables = game_data->rules;
        auto& items = actor->character.items;
        auto& header = actor->character.header;
        const auto* wielded = d2d::rules::wielded_weapon(tables, items);
        const d2d::d2s::Item* other = nullptr;
        if (wielded) {
            const int slot = wielded->slot == d2d::d2s::body_location::kRightArm ? d2d::d2s::body_location::kLeftArm : d2d::d2s::body_location::kRightArm;
            if (const int index = d2d::rules::hand_index(items, slot); index >= 0 && d2d::rules::weapon_item(tables, items[std::size_t(index)])) other = &items[std::size_t(index)];
        }
        const auto refused = [&](std::uint32_t id) { const int status = fight.skill_status(int(id), now_ms); return status == 2 || status == 7; };
        const auto potion = [&](const d2d::d2s::Item* item) {
            const auto* info = item ? d2d::rules::info_of(tables, *item) : nullptr;
            return info && d2d::rules::type_is(tables, info->type, "thro") && !d2d::rules::type_is(tables, info->type, "mele");
        };
        const auto a_throw = [&](std::uint32_t id) {
            const auto* skill = game_data->skills.get(int(id));
            return skill && !skill->itypea1.empty() && d2d::rules::type_is(tables, skill->itypea1, "thro") && skill->range == "rng" && !refused(id);
        };
        const auto hand = [&](const d2d::d2s::Item* item, std::uint32_t& skill, std::uint32_t& kept, bool left) {
            if (potion(item) && !a_throw(skill)) {
                kept = skill;
                skill = kThrow;
                if (!left) right_skill_set(fight, *actor, kThrow, now_ms);
            }
            if (refused(skill) && kept != skill && game_data->skills.get(int(kept)) && !refused(kept)) {
                skill = kept;
                if (!left) right_skill_set(fight, *actor, int(kept), now_ms);
            }
        };
        if (!wielded) return;
        hand(wielded, header.left_skill, actor->kept_left, true);
        hand(other, header.right_skill, actor->kept_right, false);
        const auto* right = game_data->skills.get(int(header.right_skill));
        actor->aura = right && right->aura ? int(header.right_skill) : 0;
    }

// The actor's NPC, trade, merc, waypoint, chat and quest-message commands; true when it took the command.
auto World::deal(const Command& command, std::uint32_t now_ms) -> bool {
        const auto& item_rules = game_data->rules;
        const int clvl = int(actor->character.stats.get(d2d::d2s::kLevel));
        if (const auto* trade = std::get_if<cmd::OpenTrade>(&command)) {
            if (std::size_t(trade->npc) >= level->npcs.size()) return true;
            // A gamble list kept past the player's last talk (CloseTrade) comes back:
            // FUN_00578ae0 rolls only when the vendor holds none for them.
            if (const auto held_list = kept_gambles.find({ level->id, trade->npc, actor->id }); trade->gamble && held_list != kept_gambles.end()) {
                actor->store = std::move(held_list->second);
                kept_gambles.erase(held_list);
                actor->store.mode = 0; actor->store.first_tab(); actor->store.pressed = {};
            } else if (trade->gamble) actor->store = d2d::rules::open_gamble(item_rules, level->npcs[std::size_t(trade->npc)].id, level->npcs[std::size_t(trade->npc)].hc_idx, clvl, actor->character.header.active_difficulty(),
                                                                actor->character.expansion, fight.spawning.proxy, fight.spawning.game, &loot.found_uniques);
            else {
                // FUN_00579430: a stock marked for it goes, unless somebody else is trading there.
                const bool shared = std::ranges::any_of(players, [&](const auto& player) { return player.get() != actor && level_of(*player) == level && player->store.npc == trade->npc && !player->store.gamble; });
                if (const auto old = stocks.find({ level->id, trade->npc }); old != stocks.end() && old->second.restock && !shared) stocks.erase(old);
                if (const auto kept = stocks.find({ level->id, trade->npc }); kept != stocks.end()) { actor->store = kept->second; actor->store.mode = 0; actor->store.first_tab(); actor->store.pressed = {}; }
                else {
                    actor->store = open_store(*game_data, *level, trade->npc, act(), actor->character.header.active_difficulty(), clvl, actor->character.expansion,
                                              fight.spawning.proxy, fight.spawning.game, &loot.found_uniques);
                    actor->store.filled_ms = now_ms;
                }
            }
            actor->store.npc = trade->npc;
            actor->store.header = actor->character.header;
            store_ids();
            actor->events.push_back(ev::OpenUI{ ev::OpenUI::trade, trade->npc });
            return true;
        }
        if (const auto* hire = std::get_if<cmd::OpenHire>(&command)) {
            hire_list(act());                         // ten offers (FUN_00576070)
            actor->events.push_back(ev::OpenUI{ ev::OpenUI::hire, hire->npc });
            return true;
        }
        // The stock item by its unit id on any tab (FUN_00577830: FUN_00552f60, then the vendor's
        // inventory or the player's gamble list holds it, else refused, line 0x7e0 / 0x7f7 / 0x805).
        if (const auto* buy = std::get_if<cmd::Buy>(&command)) {
            if (actor->store.npc < 0 || buy->item < 0) return true;
            actor->store.reduced = reduced_prices();
            int stock = -1;
            for (std::size_t page = 0; page < actor->store.tabs.size() && stock < 0; ++page)
                if (const auto found = std::ranges::find(actor->store.tabs[page], buy->item, &d2d::d2s::Item::id); found != actor->store.tabs[page].end()) {
                    actor->store.tab = int(page);
                    stock = int(found - actor->store.tabs[page].begin());
                }
            if (stock < 0) { actor->events.push_back(ev::TradeResult{ d2d::rules::Trade::refused }); return true; }
            const auto& belt = game_data->belts[std::size_t(belt_index(*game_data, actor->character.items))];
            const auto worn_by = wearer(*game_data, actor->character.header.cls, actor->character.items, actor->character.stats);
            const auto& stocked = actor->store.tabs[std::size_t(actor->store.tab)][std::size_t(stock)];
            const auto& grid = game_data->inv_layout[std::size_t(actor->character.header.cls % 7)];
            const int cols = grid.cols > 0 ? grid.cols : 10, rows = grid.rows > 0 ? grid.rows : 4;
            // The client keeps the stock item's dropsound as it asks (FUN_004b2650 0x4b27bf: FUN_004c1d60
            // into 0x7c0d5b) and plays it on the answer "bought" (FUN_004b53f0 0x4b545c, S->C 0x2a result 0).
            const auto bought_sound = item_sound(*game_data, stocked, false);
            const auto had = item_ids_now();
            const auto result = actor->store.gamble ? d2d::rules::store_gamble(item_rules, actor->store, stock, actor->character.items, actor->character.stats, cols, rows)
                                                    : d2d::rules::store_buy(item_rules, actor->store, stock, actor->character.items, actor->character.stats, belt.boxes, buy->fill,
                                                                            &worn_by, required_level(*game_data, stocked, worn_by.cls), cols, rows, &actor->tomes);
            if (result != d2d::rules::Trade::done) actor->events.push_back(ev::TradeResult{ result });   // a gamble's buy is a buy (C->S 0x32, FUN_00577830)
            else cues.cue(bought_sound, now_ms, actor->player.x, actor->player.y);
            item_ids();
            tome_add_new(had);   // each copy in through the belt (FUN_0055e9b0) or the bags (FUN_00560200, page 0): FUN_0055c270
            store_ids();
            return true;
        }
        if (const auto* sell = std::get_if<cmd::Sell>(&command)) {   // 0x54bb20
            if (actor->store.npc < 0) return true;
            // The cursor's item (mode 4) leaves by FUN_0055eea0, wherever it was lifted from: it
            // already left its belt box or body slot at the lift (C->S 0x24, FUN_00560cd0).
            const bool from_hand = actor->held && actor->held->id == sell->item;
            if (from_hand && !d2d::rules::sellable(item_rules, *actor->held)) { actor->events.push_back(ev::TradeResult{ d2d::rules::Trade::refused }); return true; }
            if (from_hand) { actor->character.items.push_back(std::move(*actor->held)); actor->held.reset(); }
            const auto found = std::ranges::find(actor->character.items, sell->item, &d2d::d2s::Item::id);
            if (found == actor->character.items.end()) return true;
            if (!d2d::rules::sellable(item_rules, *found)) { actor->events.push_back(ev::TradeResult{ d2d::rules::Trade::refused }); return true; }
            // Not stored nor on the cursor: off its body slot first (FUN_00579510
            // -> FUN_00560cd0, the item's body slot). A belt item has none and
            // something else on the cursor stops it: no sale, no message.
            const bool worn = !from_hand && found->location == d2d::d2s::item_location::kEquipped;
            if ((!from_hand && found->location == d2d::d2s::item_location::kBelt) || (worn && actor->held)) return true;
            const bool belt = worn && found->slot == d2d::d2s::body_location::kBelt;
            // A scroll or tome sold from the grid takes its count along; one sold from the hand left it at the lift (FUN_00560420).
            if (!from_hand && !worn) tome_apply(d2d::rules::tome_sold(item_rules, actor->tomes, *found));
            if (!from_hand) d2d::rules::wield_leaves(item_rules, actor->character.items, *found);   // FUN_00560cd0 -> FUN_0063d2b0
            if (const auto over = d2d::rules::store_sell(item_rules, actor->store, std::size_t(found - actor->character.items.begin()), actor->character.items, actor->character.stats); over > 0) {
                loot.enter(level);
                loot.put({ .code = "gld", .gold = int(over) }, actor->player.x, actor->player.y, 1, fight.spawning.game, now_ms);
            }
            cues.cue("item_gold", now_ms, actor->player.x, actor->player.y);
            if (belt) spill_belt(now_ms);                                          // FUN_00560cd0 -> FUN_005608c0
            return true;
        }
        if (const auto* repair = std::get_if<cmd::Repair>(&command)) {   // 0x54bb60
            if (actor->store.npc < 0) return true;
            actor->store.reduced = reduced_prices();
            if (repair->item < 0) {
                const bool any_broken = std::ranges::any_of(actor->character.items, [&](const auto& item) { return d2d::rules::repair_all_takes(item_rules, item) && d2d::rules::broken(item); });
                const auto mended = d2d::rules::store_repair_all(item_rules, actor->store, actor->character.items, actor->character.stats);
                if (mended && *mended > 0 && any_broken) hand_skills(now_ms);   // FUN_0055f900 -> FUN_0055c5c0
                if (!mended) actor->events.push_back(ev::TradeResult{ d2d::rules::Trade::no_gold });
                else if (*mended > 0) cues.cue(d2d::rules::sound_ids::kCursorRepairItem, now_ms, actor->player.x, actor->player.y);
                return true;
            }
            const auto found = std::ranges::find(actor->character.items, repair->item, &d2d::d2s::Item::id);
            if (found == actor->character.items.end()) return true;
            const bool was_broken = d2d::rules::broken(*found);
            if (d2d::rules::store_repair(item_rules, actor->store, *found, actor->character.stats)) {
                cues.cue(d2d::rules::sound_ids::kCursorRepairItem, now_ms, actor->player.x, actor->player.y);
                if (was_broken) d2d::rules::wield_enters(item_rules, actor->character.items, *found);   // FUN_0055f900 -> FUN_0063d1d0
                if (was_broken) hand_skills(now_ms);                                                     // FUN_0055f900 -> FUN_0055c5c0
            }
            return true;
        }
        // Cain's identify (FUN_00578460): 100 gold an item, all at once, unless
        // quest 4's done or its reward's due; paid purse first, then the stash
        // (FUN_00576d90).
        if (std::holds_alternative<cmd::Identify>(command)) {   // 0x54bba0
            const bool any = d2d::rules::unidentified(actor->character.items) > 0;
            const int fee = d2d::rules::quest::bit(quests(), 4, 0) || d2d::rules::quest::bit(quests(), 4, 1) ? 0 : d2d::rules::unidentified(actor->character.items) * 100;
            if (!d2d::rules::pay(actor->character.stats, fee)) return true;
            // One at a time in the list's order (FUN_00578460 -> FUN_00562590 each): a charm's pass sees the ones after it unidentified.
            for (auto& item : actor->character.items)
                if (d2d::rules::cain_identifies(item)) {
                    item.identified = true;
                    charm_identified(*game_data, actor->character, item);
                }
            if (any) cues.cue(d2d::rules::sound_ids::kCursorIdentifyItem, now_ms, actor->player.x, actor->player.y);
            return true;
        }
        // A Scroll of Identify (isc, used up) or a Tome (ibk, a charge, stat
        // 0x46) on an unidentified item (FUN_00561ed0). Nothing with an item
        // in the hand (FUN_0063c1e0, 0x561fc6). Its interaction test
        // (FUN_005678a0) is a trade's between players, which d2d's World has
        // none of. An item off the bags and body (mode 2 and up, 0x561fe7)
        // isn't read: a stored tome loses a charge all the same (floored at
        // 0, 0x562047), a belt scroll stays.
        // An empty tome (type 0x12, stat 0x46 under 1: 0x5620a5) does nothing
        // either: no sound or message, only the inventory's flag 4 cleared
        // (FUN_0055bf50) and S->C 0x7c ending its stat list.
        if (const auto* with = std::get_if<cmd::IdentifyWith>(&command)) {
            auto& items = actor->character.items;
            const auto scroll = std::ranges::find(items, with->scroll, &d2d::d2s::Item::id);
            const auto item = std::ranges::find(items, with->item, &d2d::d2s::Item::id);
            if (scroll == items.end() || item == items.end() || scroll == item || actor->held) return true;
            if (item->location != d2d::d2s::item_location::kStored && item->location != d2d::d2s::item_location::kEquipped) {
                const auto* info = d2d::rules::info_of(item_rules, *scroll);
                const bool book = info && d2d::rules::type_is(item_rules, info->type, "book");
                if (book && scroll->location == d2d::d2s::item_location::kStored) scroll->quantity = std::max(scroll->quantity - 1, 0);
                return true;
            }
            if (item->identified) return true;
            if (scroll->code == "ibk" && scroll->quantity > 0) --scroll->quantity;
            else if (scroll->code != "isc") return true;
            item->identified = true;
            charm_identified(*game_data, actor->character, *item);   // FUN_00562590 -> FUN_0055fe00
            // The read (FUN_005bf240 answered): the tome's charge (0x56214b) or the scroll
            // (0x562211, 0x5621d6 from the belt) takes its skill's count one down (FUN_0055e0d0).
            tome_apply(d2d::rules::tome_used(actor->tomes, d2d::rules::tome_skill(item_rules, *scroll)));
            cues.cue(d2d::rules::sound_ids::kCursorIdentifyItem, now_ms, actor->player.x, actor->player.y);
            if (scroll->code == "isc") items.erase(scroll);
            return true;
        }
        // The entry of that name (FUN_005770e0: the record at (id - NameFirst) x 0x10, its own name the
        // same, not hired, else refused, lines 0x685 / 0x693 / 0x69a); offered, as the list shows it.
        if (const auto* hire = std::get_if<cmd::Hire>(&command)) {
            const auto offers = hire_offers(act());
            const auto offer = std::ranges::find(offers, hire->name, &d2d::rules::MercOffer::name);
            if (offer != offers.end() && d2d::rules::hire(*offer, actor->character.header, actor->character.stats)) {
                // The entry's taken (packet 0x50 subtype 2); none left, the list rolls anew (FUN_00577010).
                for (auto& entry : hire_lists[std::size_t(act())])
                    if (d2d::rules::for_hire(entry) && entry.name == hire->name) { entry.hired = true; break; }
                hire_list(act());
                spawn_merc();
            }
            return true;
        }
        // A hire NPC brings the dead merc back (FUN_00579c00): paid, full
        // life, beside the player (FUN_00579aa0). The answer is S->C 0x2a
        // (0x579d50): 9 for another NPC or no dead merc, 0xc short of gold,
        // 5 with it back.
        if (const auto* resurrect = std::get_if<cmd::ResurrectMerc>(&command)) {
            if (!actor->character.expansion) return true;                                   // FUN_0054bc00: no answer
            auto& header = actor->character.header;
            if (std::size_t(resurrect->npc) >= level->npcs.size() || std::ranges::find(d2d::rules::kMercNpcs, level->npcs[std::size_t(resurrect->npc)].hc_idx) == d2d::rules::kMercNpcs.end()) {
                actor->events.push_back(ev::TradeResult{ d2d::rules::Trade::refused, resurrect->npc });
                return true;
            }
            const int merc_level = d2d::rules::merc_stats(game_data->rules, header.expansion(), header.merc_type, header.merc_exp).level;
            const auto result = d2d::rules::resurrect_merc(merc_level, header, actor->character.stats);
            if (result == d2d::rules::Trade::hireling) {
                // 0x574ab0: the merc's node loses its dead bit.
                spawn_merc();
                relink_merc(*game_data, actor->character.merc_items, actor->merc_hook_filing);   // FUN_00579aa0 -> FUN_00577470
                d2d::log::info("the merc is back");
            }
            actor->events.push_back(ev::TradeResult{ result, resurrect->npc });
            return true;
        }
        // Ending the talk (C->S 0x30, FUN_00572f20) frees the player's gamble
        // list (FUN_00537190) only when the vendor's talker list is then empty;
        // else the list stays theirs for their next talk.
        if (std::holds_alternative<cmd::CloseTrade>(command)) {
            const int vendor_npc = actor->store.npc;
            const auto talkers = npc_talkers.find({ level->id, vendor_npc });
            const bool others_talking = actor->store.gamble && vendor_npc >= 0 && talkers != npc_talkers.end()
                && std::ranges::any_of(talkers->second.talkers, [&](const auto& talker) { return talker.id != actor->id; });
            if (others_talking) kept_gambles[{ level->id, vendor_npc, actor->id }] = std::move(actor->store);
            actor->store = {};
            return true;
        }
        // Akara's reset (the 0x38 handler for her, hcIdx 0x94): while quest
        // 41 (the Den of Evil's reward) is open, stats and skills go back,
        // then it's used (FUN_0058fd50: bit 0 on, 1 off).
        if (const auto* respec = std::get_if<cmd::Respec>(&command)) {
            namespace quest = d2d::rules::quest;
            if (std::size_t(respec->npc) >= level->npcs.size() || level->npcs[std::size_t(respec->npc)].hc_idx != d2d::rules::monster_ids::kAkara
                || !quest::bit(quests(), d2d::rules::kRespecQuest, 1)) return true;
            const auto cls = std::size_t(std::clamp<int>(actor->character.header.cls, 0, 6));
            const auto& start = game_data->class_start[cls];
            d2d::rules::respec(actor->character.stats, { start.str, start.ene, start.dex, start.vit }, game_data->class_gains[cls]);
            // Each skill's node goes (FUN_00647280 -> FUN_00646fd0), and a hand on it takes Attack; one an item still gives stays.
            auto& hands = actor->character.header;
            const auto lost = [&](std::uint32_t skill) {
                const auto* row = game_data->skills.get(int(skill));
                return row && !row->cls.empty() && (!fight.skill_level || fight.skill_level(int(skill)) < 1);
            };
            if (lost(hands.left_skill)) hands.left_skill = 0;
            if (lost(hands.right_skill)) {
                hands.right_skill = 0;
                right_skill_set(fight, *actor, 0, now_ms);
                actor->aura = 0;
            }
            d2d::rules::quest::set(quests(), d2d::rules::kRespecQuest, 0);
            d2d::rules::quest::set(quests(), d2d::rules::kRespecQuest, 1, false);
            d2d::log::info("Akara reset the stat and skill points");
            return true;
        }
        // Warriv's caravan (FUN_00579d60): hcIdx 0x9b, once quest 6 is done,
        // to Lut Gholein (FUN_0054b830(0x28, 0)); Act 2 opens (FUN_005467e0:
        // quest 7 bits 0 and 13) and its town's waypoint is active. hcIdx 0xaf
        // back to the camp (FUN_0054b830(1, 5): spawn index 5, DS1 special 31).
        if (const auto* caravan = std::get_if<cmd::Caravan>(&command)) {
            namespace quest = d2d::rules::quest;
            if (std::size_t(caravan->npc) >= level->npcs.size()) return true;
            const int hc_idx = level->npcs[std::size_t(caravan->npc)].hc_idx;
            // Meshif (FUN_00579d60 hcIdx 0xd2): once quest 14 is done, to Kurast
            // Docks (FUN_0054b830(0x4b, 0)); FUN_005467e0: unless Act 3 is open
            // (quest 15 bit 0), quest 10's bits 0 and 13 if not yet (and
            // FUN_00544160 takes "msf " / "vip " off the player), then quest
            // 15's bits 0 and 13; the town's waypoint. hcIdx 0x108 back to
            // Lut Gholein (FUN_0054b830(0x28, 5): spawn index 5, DS1 special 31,
            // the harbour; Warriv's caravan from the camp asks index 0).
            if (hc_idx == d2d::rules::monster_ids::kMeshifAct3) {
                if (const Level* lut = game_data->level(d2d::rules::level_ids::kLutGholein)) {
                    const auto spot = lut->spawn_at[5].first >= 0 ? lut->spawn_at[5] : lut->start;
                    if (spot.first >= 0) arrive(lut, spot.first, spot.second, "Meshif's boat");
                }
                return true;
            }
            if (hc_idx == d2d::rules::monster_ids::kMeshif) {
                if (!quest::bit(quests(), d2d::rules::SevenTombsQuest::kQuest, 0)) return true;
                const Level* docks = game_data->level(d2d::rules::level_ids::kKurastDocks);
                if (!docks || docks->start.first < 0) { d2d::log::warn("Kurast Docks didn't build; the boat stays"); return true; }
                if (!quest::bit(quests(), 15, 0)) {
                    if (!quest::bit(quests(), 10, 0)) {
                        d2d::rules::quest::set(quests(), 10, 0); d2d::rules::quest::set(quests(), 10, 13);
                        for (const char* code : { "msf", "vip" }) take_carried(code);
                    }
                    d2d::rules::quest::set(quests(), 15, 0); d2d::rules::quest::set(quests(), 15, 13);
                    d2d::rules::NpcReturns::mark(congrats(), 1);                   // FUN_00544fa0(1): Lut Gholein's
                    start_movie(3);                                                // S->C 0x61 {3}: Act03start (FUN_005467e0)
                }
                set_waypoint(waypoint_index(*game_data, d2d::rules::level_ids::kKurastDocks));
                arrive(docks, docks->start.first, docks->start.second, "Meshif's boat");
                return true;
            }
            if (hc_idx == d2d::rules::monster_ids::kWarrivAct2) {
                const auto& camp = game_data->town;
                const auto spot = camp.spawn_at[5].first >= 0 ? camp.spawn_at[5] : camp.start;
                arrive(&camp, spot.first, spot.second, "Warriv's caravan");
                return true;
            }
            if (hc_idx != d2d::rules::monster_ids::kWarriv || !quest::bit(quests(), d2d::rules::AndyQuest::kQuest, 0)) return true;
            const Level* lut_gholein = game_data->level(d2d::rules::level_ids::kLutGholein);
            if (!lut_gholein || lut_gholein->start.first < 0) { d2d::log::warn("Lut Gholein didn't build; the caravan stays"); return true; }
            if (!quest::bit(quests(), 7, 0)) {                                 // S->C 0x61 {2}: Act02start; FUN_00544fa0(0): the camp's
                d2d::rules::quest::set(quests(), 7, 0); d2d::rules::quest::set(quests(), 7, 13); start_movie(2);
                d2d::rules::NpcReturns::mark(congrats(), 0);
            }
            set_waypoint(waypoint_index(*game_data, d2d::rules::level_ids::kLutGholein));
            // The arrival's level change runs the quests' enter hooks: Andariel's
            // (the Rogues get Cain if he's still caged, FUN_00596de0 / FUN_00597310).
            // Act 1's levels stay built: game.exe's server keeps every act till the game ends (FUN_0052c7f0).
            arrive(lut_gholein, lut_gholein->start.first, lut_gholein->start.second, "Warriv's caravan");
            return true;
        }
        // Charsi's imbue (FUN_00579d60, kind 0 at hcIdx 0x9a): while it's
        // due (quest 3 bit 1), the item in hand made anew, rare; the
        // reward's used (FUN_00591790).
        // The same C->S 0x38 kind 0 at Larzuk (0x1ff: quest 0x23 bit 1) sockets
        // the item in hand (socket_item, FUN_005877c0), at Anya (0x200: quest
        // 0x26 bit 1) puts the player's name on it (flag 0x1000000, FUN_0058bc00).
        // Not the cursor item: no answer (FUN_00578610, 0x579f75). Else S->C
        // 0x58 answers 7, refused (0x579fc6, 0x57a002, 0x57a2e6, 0x57a54a), or
        // 6, done (0x57a1b4, 0x57a488, 0x57a63f): ev::ServiceResult.
        // Each service takes the item off the cursor (FUN_0055eea0) and puts
        // it in the inventory's free spot (FUN_00560200(.., 0, 0, 1, 1, 0),
        // called in each of FUN_00579d60's three branches), with no room on the ground at the
        // player (FUN_00555da0 / FUN_00558aa0).
        if (const auto* given = std::get_if<cmd::ObjectItem>(&command)) { object_item(*given, now_ms); return true; }
        if (const auto* hover = std::get_if<cmd::DoorHover>(&command)) { door_hover(hover->npc, now_ms); return true; }
        if (const auto* imbue = std::get_if<cmd::Imbue>(&command)) {
            if (std::size_t(imbue->npc) >= level->npcs.size() || !actor->held || actor->held->id != imbue->item) return true;
            const int service_npc = level->npcs[std::size_t(imbue->npc)].hc_idx;
            const auto answer = [&](bool done) { actor->events.push_back(ev::ServiceResult{ imbue->npc, done ? 6 : 7 }); return true; };
            const auto put_back = [&] {
                const auto& layout = game_data->inv_layout[std::size_t(actor->character.header.cls % 7)];
                std::vector<const d2d::d2s::Item*> stored;
                for (const auto& other : actor->character.items)
                    if (other.location == d2d::d2s::item_location::kStored && other.panel == d2d::d2s::item_panel::kInventory) stored.push_back(&other);
                const auto [width, height] = d2d::rules::item_size(game_data->rules, actor->held->code);
                if (const auto [column, row] = d2d::rules::free_spot(game_data->rules, stored, layout.cols, layout.rows, width, height, true);
                    column < 0 || !d2d::rules::put_in_grid(game_data->rules, actor->character.items, actor->held, d2d::d2s::item_panel::kInventory, layout.cols, layout.rows, column, row)) {
                    loot.enter(level);                       // the player's floor, as cmd::Drop: a respawn changes level without it
                    loot.place(std::move(*actor->held), actor->player.x, actor->player.y, now_ms);
                }
                actor->held.reset();
            };
            if (service_npc == d2d::rules::SiegeQuest::kLarzuk) {
                if (!d2d::rules::quest::bit(quests(), d2d::rules::SiegeQuest::kQuest, 1) || !d2d::rules::socketable(item_rules, *actor->held)) return answer(false);
                actor->held = d2d::rules::socket_item(item_rules, *actor->held);
                siege.socketed(quests());
                d2d::log::info("Siege on Harrogath: Larzuk put {} sockets in the {}", actor->held->sockets, actor->held->code);
                put_back();
                return answer(true);
            }
            if (service_npc == d2d::rules::BetrayalQuest::kAnya) {
                if (!d2d::rules::quest::bit(quests(), d2d::rules::BetrayalQuest::kQuest, 1) || !d2d::rules::nameable(item_rules, *actor->held)) return answer(false);
                actor->held->personalized = true;
                actor->held->owner = actor->character.header.name;
                betrayal.personalized(quests());
                d2d::log::info("Betrayal of Harrogath: Anya personalized the {}", actor->held->code);
                put_back();
                return answer(true);
            }
            if (service_npc != d2d::rules::monster_ids::kCharsi) return true;
            if (!d2d::rules::quest::bit(quests(), d2d::rules::ToolsQuest::kQuest, 1) || !d2d::rules::imbuable(item_rules, *actor->held, actor->character.expansion)) return answer(false);
            auto made = d2d::rules::imbue_item(item_rules, *actor->held, int(actor->character.stats.get(d2d::d2s::kLevel)), fight.spawning.game);
            made.location = actor->held->location; made.panel = actor->held->panel; made.column = actor->held->column; made.row = actor->held->row;
            actor->held = std::move(made);
            tools.imbued(quests());
            d2d::log::info("Tools of the Trade: Charsi imbued the {}", actor->held->code);
            put_back();
            return answer(true);
        }
        // 0x54c940, 0x54c990: to a run, to a walk.
        if (const auto* run = std::get_if<cmd::Run>(&command)) { actor->running = run->running; return true; }
        if (const auto* chat = std::get_if<cmd::Chat>(&command)) {
            // The talker list: the old talk's end (FUN_00572f20, C->S 0x30), the
            // new one's chat (FUN_00572e60, C->S 0x2f). A talk the client opened
            // with no talk start here (a speech, an item panel) joins first: d2d's
            // call, so the NPC stands for it as before. The end goes to every NPC
            // here the player's listed on but the new chat's: game.exe's client
            // shows each talk it starts, d2d's may not (a partner's window the
            // screen can't take, a menu shut before its first report).
            for (auto talkers = npc_talkers.begin(); talkers != npc_talkers.end();) {
                const auto& [level_id, npc] = talkers->first;
                if (level_id == level->id && npc != chat->npc && talkers->second.has(actor->id)) {
                    static_cast<void>(talkers->second.end(actor->id));   // its gamble list was settled at CloseTrade
                    if (talkers->second.talkers.empty()) { talkers = npc_talkers.erase(talkers); continue; }
                }
                ++talkers;
            }
            if (chat->npc >= 0) {
                auto& talkers = npc_talkers[{ level->id, chat->npc }];
                if (!talkers.has(actor->id)) static_cast<void>(talkers.add(actor->id, {}));
                talkers.mark(actor->id);
            }
            if (chat->npc < 0 && std::size_t(actor->talking[0]) < level->npcs.size()) {
                const int hc_idx = level->npcs[std::size_t(actor->talking[0])].hc_idx;
                act1_talk_closed(hc_idx);
                act2_talk_closed(hc_idx);
                act3_talk_closed(hc_idx);
                act4_talk_closed(hc_idx);
                act5_talk_closed(hc_idx);
            }
            actor->talking = { chat->npc, -1, -1 };
            return true;
        }
        // FUN_0054c5d0 / FUN_00584f60: only to another active waypoint; arrival by its preset
        // (tile + 3 subtiles, FUN_0066ad80), which lights up if it's dark.
        // game.exe's 10 s refusal counts from the player's last hostile
        // declaration (player data +0x160, written only by FUN_0055b720 from
        // FUN_005a5e50), not from a level change: FUN_0054c5d0 refuses while
        // GetTickCount is under that stamp + 10000 (32-bit, so it wraps), ends the
        // interaction and goes no further. A level change writes nothing.
        // A hosted client's C->S 0x5d (cmd::PartyScreen action 4) reaches toggle_hostility
        // through party_action; its 0x5a lines go out as ev::Message, and each View carries
        // the relation words S->C 0x8c sends (view.cpp's player rows).
        // Another act (FUN_0053aec0 -> FUN_0053acc0): the client goes to state 5 (FUN_005386d0), gets S->C 0x05
        // and 0x03, and its world updates stop till FUN_0052d440 sends 0x04 once the arrival's rooms are up
        // (FUN_0061a460). arrive() builds them (rooms_up) in the same frame, so the View goes on; the client
        // shows its loading screen for the act's load (ClientSession::act_loading).
        if (const auto* travel = std::get_if<cmd::Waypoint>(&command)) {
            // FUN_0054c5d0 tests the clock before the target (FUN_00549570), speaking
            // event 0x13 (FUN_00553380 at 0x54c61c) and ending interaction (FUN_00554190).
            // Level 0 is the panel shut with no travel (FUN_00584f60 ends it too); after a travel's
            // own 0x49 ended it, d2d's client's report of the shut panel does nothing.
            if (travel->level == 0 && !actor->waypoint_open) return true;
            actor->waypoint_open = false;
            if (d2d::rules::waypoint_refused(actor->hostile_at, now_ms)) {
                fight.impossible(now_ms);                                      // FUN_00553380(player, 0x13, player)
                return true;
            }
            const int index = waypoint_index(*game_data, travel->level);
            if (std::size_t(travel->npc) >= level->npcs.size() || level->npcs[std::size_t(travel->npc)].operate_fn != d2d::rules::operate_fn::kWaypoint
                // 0x547f50
                || travel->level == level->id || !actor->character.header.waypoint(actor->character.header.active_difficulty(), index)) return true;
            if (host_warps) return true;                       // joined: the host's 0x49 moves us, its reassign brings us
            const Level* destination = game_data->level(travel->level);
            if (!destination || destination->ds1.width() == 0) { d2d::log::info("not implemented: level {} (a waypoint)", travel->level); return true; }
            const auto [arrive_x, arrive_y] = waypoint_arrival(*game_data, *destination);
            arrive(destination, arrive_x, arrive_y, "a waypoint");
            if (const auto found = std::ranges::find(destination->npcs, 23, &Npc::operate_fn); found != destination->npcs.end() && found->mode == "NU")
                // 0x547170, 0x547210: queued, and lit as its room comes up.
                operated.try_emplace({ destination, int(found - destination->npcs.begin()) }, now);
            return true;
        }
        if (const auto* watched = std::get_if<cmd::QuestWatched>(&command)) {
            if (watched->quest >= 0 && watched->quest < d2d::rules::quest::kWatchable) d2d::rules::quest::set(quests(), watched->quest, d2d::rules::quest::kDoneWatched);
            return true;
        }
        if (std::holds_alternative<cmd::UpdateQuests>(command)) {
            if (hosted_quests) return true;
            std::erase_if(actor->events, [](const Event& event) { return std::holds_alternative<ev::QuestLogs>(event); });   // one answer a View
            actor->events.push_back(ev::QuestLogs{ current_quest_logs(quests()) });
            return true;
        }
        if (const auto* message = std::get_if<cmd::QuestMessage>(&command)) {   // only what that NPC has to say; 0x54ba90
            if (hosted_quests || std::size_t(message->npc) >= level->npcs.size()) return true;
            if (level->npcs[std::size_t(message->npc)].operate_fn == d2d::rules::operate_fn::kJournal) {     // the journal's 396 (a2q4's +0xcc: no NPC)
                if (arcane.said(quests(), game_bits, -1, message->string, room_of(*level, actor->player.x, actor->player.y), actor->id)) canyon_portal(now);
                return true;
            }
            if (level->npcs[std::size_t(message->npc)].operate_fn == d2d::rules::operate_fn::kMoldyTome) {   // the tome's 127 (FUN_00594960: no NPC check)
                if (message->string == d2d::rules::TowerQuest::kTome && !closed_at_join[std::size_t(d2d::rules::TowerQuest::kQuest)]) {
                    if (tower.read_tome(quests(), actor->id)) each_in_game([&](Player&, int) { tower.mark(quests()); });   // FUN_00594960
                    d2d::log::info("The Forgotten Tower: read the Moldy Tome");
                }
                return true;
            }
            const int hc_idx = level->npcs[std::size_t(message->npc)].hc_idx;
            if (!std::ranges::contains(quest_talk(hc_idx, false), message->string, &d2d::rules::QuestMsg::string)) return true;
            act1_said(hc_idx, message->string);
            act2_said(hc_idx, message->string);
            act3_said(hc_idx, message->string);
            act4_said(hc_idx, message->string);
            act5_said(hc_idx, message->string);
            d2d::rules::TownIntros::said(quests(), town_intros(), hc_idx, message->string);
            return true;
        }
        return false;
    }

/**
 * Apply a gameplay command to the active world actor after checking its state and command-specific
 * rules. A fresh move to the exact current position explicitly stops walking without choosing a new
 * facing.
 */
// game.exe's dispatcher (FUN_0054d750) gates most packets on
// FUN_0057eec0(1, 0, 0): state 0x36, or mode 0 / 0x11; walking passes
// (network.md).
auto World::apply(const Command& command, std::uint32_t now_ms) -> void {
        if (const auto* dismiss = std::get_if<cmd::DismissEffect>(&command)) {
            if (!game_data || !dismiss_effects || !dismiss->instance || fight.dead()) return;
            bool removed = false;
            if (dismiss->kind == 0) {
                const auto found = std::ranges::find(actor->self_states, dismiss->instance, &Fight::SelfState::instance);
                if (found == actor->self_states.end() || now_ms >= found->until) return;
                const auto* skill = game_data->skills.get(found->skill);
                if (!skill || !dismissible_self_effect(skill->name)) return;
                if (actor->absorb_skill == found->skill) {
                    actor->absorb_pool = actor->absorb_frac = 0;
                    actor->absorb_skill = -1;
                }
                actor->self_states.erase(found);
                removed = true;
            } else if (dismiss->kind == 1 && actor->boost.instance == dismiss->instance && now_ms < actor->boost.until
                       && dismissible_shrine_effect(shrine_code(actor->boost.shrine), actor->boost.stats)) {
                if (shrine_code(actor->boost.shrine) == 14)
                    actor->character.stats.values[d2d::d2s::kStamina] = actor->character.stats.values[d2d::d2s::kMaxStamina];
                actor->boost = {};
                removed = true;
            }
            if (removed) fight.update_fighters(now_ms);
            return;
        }
        if (const auto* click = std::get_if<cmd::PartyScreen>(&command)) {   // C->S 0x5d / 0x5e (world/party.cpp)
            Player* other = click->action == 9 ? actor : player_by_id(click->player);   // LEAVE: the sender (d2d's wire names no one)
            if (other && click->action >= 0 && click->action <= 10) party_action(*other, click->action, click->bits, now_ms);
            return;
        }
        // FUN_0054c070: one a frame each (unit event waiting, +0xc4 bit 10); every client that sees the player plays it (0x2c).
        if (const auto* phrase = std::get_if<cmd::Phrase>(&command)) {
            if (phrase->which < 0 || phrase->which > 7 || actor->phrase_ms == now_ms) return;
            actor->phrase_ms = now_ms;
            cues.cue_on(unit_key(kSoundOnPlayer, actor->id), d2d::rules::sound_ids::phrase(actor->character.character_class, phrase->which) + int(now_ms / 40 & 1), now_ms,
                        actor->player.x, actor->player.y);
            return;
        }
        if (const auto* say = std::get_if<cmd::Say>(&command)) {   // typed chat: to everyone in the game
            if (!say->text.empty()) announce({ ev::Message::chat, actor->character.name, std::string(d2d::tbl::units_within(say->text, 255)), 0, actor->id });
            d2d::log::info("chat: {}: {}", actor->character.name, say->text);
            return;
        }
        // The character's own: through whatever the player's doing.
        if (const auto* stat_point = std::get_if<cmd::StatPoint>(&command)) {
            if (stat_point->stat < 0 || stat_point->stat > 3 || stat_point->count < 1) return;
            (void)d2d::rules::spend_stat_points(actor->character.stats, stat_point->stat, std::min<int>(stat_point->count, int(actor->character.stats.get(d2d::d2s::kStatPts))),
                                          game_data->class_gains[std::size_t(actor->character.header.cls)]);
            return;
        }
        if (const auto* skill_point = std::get_if<cmd::SkillPoint>(&command)) {   // 0x54bd90
            const auto attributes = fight.attribute_totals();
            if (actor->character.stats.get(d2d::d2s::kSkillPts) > 0
                && d2d::rules::can_learn(game_data->rules, actor->character.header.cls, skill_point->skill, actor->character.stats.skills, int(actor->character.stats.get(d2d::d2s::kLevel)), attributes))
                (void)d2d::rules::learn_skill(game_data->rules, actor->character.header.cls, skill_point->skill, actor->character.stats.skills, actor->character.stats, attributes);
            return;
        }
        // The weapon switch (C->S 0x60, FUN_0054ce70 -> ItemMode.cpp's
        // FUN_005616a0): an expansion character's hands (body slots 4 / 5)
        // and the switch's (0xb / 0xc) trade places, and the left / right
        // skills the pair the other set kept (player data +0x80 / +0x84); a kept
        // one no longer usable (FUN_00647960 says 2 or 7) gives way to the
        // skill list's current one (+8 / +0xc: FUN_00620190 / FUN_006201d0),
        // the one before the switch. Not while dying or dead (FUN_005541b0),
        // nor while a skill's in use: FUN_0054ce70 asks the unit's current
        // skill (FUN_00620250) first, set as a skill starts (FUN_00580a70)
        // and cleared as its mode ends (FUN_0057f020): the attacks, the
        // casts, the throw and the sequences here.
        // The walk up to a skill's target holds none, so it switches there:
        // FUN_00548a50 starts it with skill 0 and the walk's start clears the
        // used skill (FUN_0057f090, 0x57f11f; tools/emu/skill_walk_hold.py).
        // 0x623300, 0x623350: the kept pair, read and set.
        if (std::holds_alternative<cmd::SwapWeapons>(command)) {
            namespace body = d2d::d2s::body_location;
            const int mode = actor->pmode;
            if (!actor->character.expansion || fight.dead() || attack_mode(mode) || mode == kModeA2 || mode == kModeSC || mode == kModeTH) return;
            // The hands come off first, right then left (FUN_0063d2b0 each),
            // then the switch's go in, right then left (FUN_0063d1d0 each).
            auto& items = actor->character.items;
            const auto& rules_tables = game_data->rules;
            const auto worn_at = [&](int slot) { return d2d::rules::hand_index(items, slot); };
            const int hands[2] = { worn_at(body::kRightArm), worn_at(body::kLeftArm) };
            const int spares[2] = { worn_at(body::kRightArmSwitch), worn_at(body::kLeftArmSwitch) };
            for (const int index : hands)
                if (index >= 0) {
                    d2d::rules::wield_leaves(rules_tables, items, items[std::size_t(index)]);
                    items[std::size_t(index)].slot += body::kRightArmSwitch - body::kRightArm;
                }
            for (const int index : spares)
                if (index >= 0) {
                    items[std::size_t(index)].slot -= body::kRightArmSwitch - body::kRightArm;
                    d2d::rules::wield_enters(rules_tables, items, items[std::size_t(index)]);
                }
            auto& header = actor->character.header;
            if (header.right_skill == std::uint32_t(kResurrectSkill)) header.right_skill = actor->right_before;   // co-op's Resurrect stays with no set
            header.weapon_set ^= 1;
            // FUN_00647960 on the hands now worn (0x561a1f / 0x561a8e): its status 7 (level 0) or
            // 2 (the weapon gate, Throw's too: skill_refused) gives way.
            const auto usable = [&](std::uint32_t id, bool left) {
                const auto* skill = game_data->skills.get(int(id));
                return skill && !skill->passive && (!left || skill->leftskill) && skill_level(*game_data, actor->character, int(id), {}) > 0
                    && !skill_refused(*game_data, actor->character, int(id));
            };
            // FUN_006231a0 / FUN_00623120 (0x56174f, 0x56175d) read the left / right pair the other
            // set kept; FUN_00622f80 / FUN_00622ff0 (0x561763, 0x561769) then keep the ones in use
            // there. Each reader also resets its hand's throwing-potion kept skill (+0x74 / +0x70)
            // to Attack and the kept weapon (+0x90) to -1, for which ReEquip (FUN_0057ff70) finds
            // no item: d2d's 0. Their +0x94 = 0 needs no d2d field: nothing in game.exe reads player data
            // +0x94 (tools/emu/player_data_94.py, stubs.md).
            actor->kept_left = actor->kept_right = 0;
            actor->kept_weapon = 0;
            std::swap(header.left_skill, header.left_swap);
            std::swap(header.right_skill, header.right_swap);
            header.left_skill = usable(header.left_skill, true) ? header.left_skill : header.left_swap;
            if (usable(header.right_skill, false)) right_skill_set(fight, *actor, int(header.right_skill), now_ms);   // FUN_005701b0 at 0x561aa9
            else header.right_skill = header.right_swap;
            const auto* right = game_data->skills.get(int(header.right_skill));
            actor->aura = right && right->aura ? int(header.right_skill) : 0;
            return;
        }
        if (const auto* select = std::get_if<cmd::SelectSkill>(&command)) {
            if (select->skill == kResurrectSkill && (select->left || players.size() < 2)) return;   // the right button's, in co-op
            if (select->skill == kResurrectSkill && actor->character.header.right_skill != std::uint32_t(kResurrectSkill)) actor->right_before = actor->character.header.right_skill;
            (select->left ? actor->character.header.left_skill : actor->character.header.right_skill) = std::uint32_t(select->skill);
            if (!select->left) right_skill_set(fight, *actor, select->skill, now_ms);   // FUN_005701b0 at 0x54bee4
            if (!select->left) if (const auto* skill = game_data->skills.get(select->skill)) actor->aura = skill->aura ? select->skill : 0;
            return;
        }
        if (std::holds_alternative<cmd::CloseStorage>(command)) {
            // FUN_00554190, as FUN_00564d50 (0x12) and FUN_00566ae0 (0x17) end the interaction
            (std::get<cmd::CloseStorage>(command).cube ? actor->cube_open : actor->storage_open) = false;
            tome_rebuild();
            return;
        }
        if (std::holds_alternative<cmd::Transmute>(command)) {
            // What it makes goes into the cube (page 3) by FUN_00560200, which adds; what it
            // used up leaves no count (the cube's close rebuilds them, FUN_00566ae0).
            const auto had = item_ids_now();
            transmute(now_ms);
            tome_add_new(had);
            return;
        }
        if (const auto* drop = std::get_if<cmd::DropGold>(&command)) {        // FUN_00535510
            auto& carried = actor->character.stats.values[d2d::d2s::kGold];
            const std::int64_t most = actor->character.stats.values[d2d::d2s::kLevel] * 10000;
            if (drop->amount > 0 && drop->amount <= carried && drop->amount <= most && !fight.dead()) {
                carried = d2d::rules::purse_after(carried - drop->amount, int(actor->character.stats.values[d2d::d2s::kLevel]));
                loot.enter(level);
                const auto before = loot.ground.size();
                loot.put({ .code = "gld", .gold = drop->amount }, actor->player.x, actor->player.y, 1, fight.spawning.game, now_ms);
                if (loot.ground.size() > before) loot.ground.back().dropped_by = loot.ground.back().owner = actor->id;
            }
            return;
        }
        if (const auto* gold = std::get_if<cmd::StashGold>(&command)) {         // FUN_00564d50
            using namespace d2d::d2s;
            constexpr std::int64_t kStashGoldMax = 2500000;                    // FUN_00623460
            auto& values = actor->character.stats.values;
            const std::int64_t amount = gold->amount, carried = values[kGold], bank = values[kGoldBank];
            if (gold->deposit && amount > 0 && amount <= carried) {
                const std::int64_t moved = std::min(amount, std::max<std::int64_t>(kStashGoldMax - bank, 0));
                values[kGold] -= moved; values[kGoldBank] += moved;
            } else if (!gold->deposit && amount > 0 && amount <= bank && carried + amount <= values[kLevel] * 10000) {
                values[kGoldBank] -= amount; values[kGold] += amount;
            }
            return;
        }
        // FUN_0054bf60 -> FUN_00544840: a bkd read; FUN_00593cb0 draws the
        // order if it's not drawn and sends it (S->C 0x50 subtype 4).
        if (const auto* read = std::get_if<cmd::ReadScroll>(&command)) {
            const auto found = std::ranges::find(actor->character.items, read->item, &d2d::d2s::Item::id);
            if (found == actor->character.items.end() || found->code != "bkd" || hosted_quests) return;
            if (!cain.ordered) cain.stone_order(fight.spawning.quests.low, fight.spawning.quests.high);
            ev::StoneOrder stones;
            std::ranges::transform(cain.order, stones.order.begin(), [](int stone) { return stone - d2d::rules::object_ids::kStoneAlpha; });
            actor->events.push_back(std::move(stones));
            return;
        }
        if (const auto* use = std::get_if<cmd::UseItem>(&command)) {
            const auto found = std::ranges::find(actor->character.items, use->item, &d2d::d2s::Item::id);
            if (found != actor->character.items.end() && (found->code == "tsc" || found->code == "tbk")) read_portal(found, now_ms);
            else if (found != actor->character.items.end() && found->code == "box") {   // the Cube opened (FUN_005bf0c0)
                // Busy with the stash, that interaction ends (its tomes rebuilt); busy otherwise, nothing.
                if (std::exchange(actor->storage_open, false)) tome_rebuild();
                if (!player_busy(*actor)) {
                    actor->cube_open = true;   // FUN_00554120(player, 4, id), till its close button
                    tome_rebuild();
                }
            }
            else if (found != actor->character.items.end() && found->code == d2d::rules::GoldenBirdQuest::kPotion) {   // the Potion of Life (0x55e44e)
                if (!hosted_quests && d2d::rules::GoldenBirdQuest::drink(quests())) {
                    actor->character.stats.values[d2d::d2s::kMaxLife] += std::int64_t(d2d::rules::GoldenBirdQuest::kLifeBonus) << 8;
                    actor->character.items.erase(found);
                    d2d::log::info("The Golden Bird: the Potion of Life, +20 life");
                }
            }
            else if (found != actor->character.items.end() && found->code == "ass") {   // the Book of Skill (0x55e3d0)
                if (!hosted_quests && d2d::rules::RadamentQuest::read_book(quests())) {   // a joined game's: the host's (the use went to it)
                    ++actor->character.stats.values[d2d::d2s::kSkillPts];
                    actor->character.items.erase(found);
                    d2d::log::info("Radament's Lair: the Book of Skill, a skill point");
                }
            }
            else if (found != actor->character.items.end() && found->code == d2d::rules::PrisonQuest::kScrollCode) {   // the Scroll of Resistance (0x55e4b4)
                if (!hosted_quests && d2d::rules::PrisonQuest::read_scroll(quests())) {   // its resistances: panel_stats (scroll_resist)
                    actor->character.items.erase(found);
                    d2d::log::info("Prison of Ice: the Scroll of Resistance read");
                }
            }
            else fight.drink_item(use->item, now_ms);
            return;
        }
        if (const auto* merc_item = std::get_if<cmd::MercItem>(&command)) {   // 0x61 (FUN_0054d430)
            if (fight.dead() || !actor->merc || actor->merc->hit_points <= 0 || !actor->character.expansion) return;
            auto& worn = actor->character.merc_items;
            if (!actor->held && merc_item->slot >= 1 && merc_item->slot <= 10) {          // FUN_0054d130: off the merc into the hand
                if (const auto found = std::ranges::find(worn, merc_item->slot, &d2d::d2s::Item::slot); found != worn.end()) {
                    actor->held = std::move(*found);
                    worn.erase(found);
                    actor->held->location = d2d::d2s::item_location::kStored;
                    actor->held->slot = 0;
                    d2d::rules::restamp_worn_sets(worn);                          // FUN_0055df00, then
                    relink_merc(*game_data, worn, actor->merc_hook_filing);       // FUN_0055f500 on the merc (0x54d20c)
                }
                return;
            }
            if (!actor->held || merc_item->slot != 0) return;
            if (fight.feed_merc_item(*actor->held, now_ms)) { actor->held.reset(); return; }   // FUN_005bf240: a potion it drinks
            // FUN_0062eaf0 reads the merc's stats with its gear, as the panel shows them.
            const auto& merc_row = actor->merc_st;
            const auto gear = fight.merc_gear();
            const int merc_str = int(merc_row.str + gear.sum[std::size_t(d2d::d2s::kStr)]), merc_dex = int(merc_row.dex + gear.sum[std::size_t(d2d::d2s::kDex)]);
            const auto* hireling = d2d::rules::hireling_row(game_data->rules, actor->character.header.expansion(), int(actor->character.header.merc_type), merc_row.level);
            const int slot = hireling ? d2d::rules::merc_slot(game_data->rules, *actor->held, hireling->cls, merc_str, merc_dex, merc_row.level) : 0;
            if (slot == 0) return;                                                         // FUN_00553380: no
            cues.cue(item_sound(*game_data, *actor->held, false), now_ms, actor->player.x, actor->player.y);   // FUN_0048b7c0: its dropsound
            auto put = std::move(*actor->held);
            actor->held.reset();
            if (const auto found = std::ranges::find(worn, slot, &d2d::d2s::Item::slot); found != worn.end()) {   // what was there into the hand
                actor->held = std::move(*found);
                worn.erase(found);
                actor->held->location = d2d::d2s::item_location::kStored;
                actor->held->slot = 0;
                d2d::rules::file_hooks(gear_hung_props(*game_data, worn), actor->merc_hook_filing);   // off before the new one's on
            }
            put.location = d2d::d2s::item_location::kEquipped;
            put.slot = slot;
            worn.push_back(std::move(put));
            d2d::rules::stats_on(worn, worn.back());          // FUN_005606b0 -> FUN_0055c2c0: the newest, whatever it was
            d2d::rules::file_hooks(gear_hung_props(*game_data, worn), actor->merc_hook_filing);
            merc_set_pass(*game_data, worn, actor->merc_hook_filing);   // FUN_005606b0 -> FUN_0055dbc0, then FUN_0055df00
            return;
        }
        if (const auto* use_belt = std::get_if<cmd::UseBelt>(&command)) {
            if (use_belt->slot >= 0 && use_belt->slot < 4 && !fight.dead()) { if (use_belt->merc) fight.feed_merc(use_belt->slot, now_ms); else fight.drink(use_belt->slot, now_ms); }
            return;
        }
        // The cursor (cursor.hpp works out which from a click).
        const auto& tables = game_data->rules;
        const int cls = actor->character.header.cls;
        // Picked up: the item's usesound (FUN_00487740, FUN_00498a90); put in a
        // grid, the belt or a body slot: its dropsound (FUN_004c1d60's callers).
        // The put_* calls move the held item away, so its name is read first.
        const auto sound_cue = [&](std::string_view sound) { cues.cue(sound, now_ms, actor->player.x, actor->player.y); };
        const auto item_cue = [&](const d2d::d2s::Item& item, bool use) { sound_cue(item_sound(*game_data, item, use)); };
        // 0x549150, 0x5492f0, 0x54acd0, 0x54aec0, 0x54b450: C->S item to the cursor: stored, worn, belt.
        if (const auto* to_cursor = std::get_if<cmd::ToCursor>(&command)) {
            const auto found = std::ranges::find(actor->character.items, to_cursor->item, &d2d::d2s::Item::id);
            const bool belt = found != actor->character.items.end() && found->location == d2d::d2s::item_location::kEquipped && found->slot == d2d::d2s::body_location::kBelt;
            // One out of a belt box (C->S 0x24, FUN_00562250): its column drops after (FUN_0055edc0).
            const int belt_box = found != actor->character.items.end() && found->location == d2d::d2s::item_location::kBelt ? found->column : -1;
            if (!actor->held && found != actor->character.items.end()) d2d::rules::wield_leaves(tables, actor->character.items, *found);   // FUN_00560cd0 -> FUN_0063d2b0
            if (!actor->held && found != actor->character.items.end()
                && d2d::rules::pick_up(actor->character.items, actor->held, std::size_t(found - actor->character.items.begin()))) {
                tome_remove(*actor->held);                               // FUN_00560420 (any page) / FUN_00562250 (the belt): FUN_0055c6e0
                item_cue(*actor->held, true);
                if (belt) spill_belt(now_ms);                            // FUN_00560cd0
                d2d::rules::belt_column_drop(actor->character.items, belt_box);
            }
            return;
        }
        if (const auto* drop = std::get_if<cmd::Drop>(&command)) {           // FUN_0054ab40: the item in hand, not while dead
            if (actor->held && actor->held->id == drop->item && !fight.dead()) {   // FUN_005490e0: the cursor item of that id
                loot.enter(level);
                const std::string dropped_code = actor->held->code;
                loot.place(std::move(*actor->held), actor->player.x, actor->player.y, now_ms);
                actor->held.reset();
                if (dropped_code == "box") {
                    // FUN_00563c00 -> FUN_00563840 (rules::empty_cube): each item that lands in
                    // the bags counts again for its tome skill (FUN_0055c270, itemmode.md).
                    std::vector<int> moved;
                    for (const auto& item : actor->character.items)
                        if (item.location == d2d::d2s::item_location::kStored && item.panel == d2d::d2s::item_panel::kCube) moved.push_back(item.id);
                    const auto& layout = game_data->inv_layout[std::size_t(actor->character.header.cls)];
                    auto spilt = d2d::rules::empty_cube(game_data->rules, actor->character.items, layout.cols, layout.rows);
                    for (const int id : moved)
                        if (const auto kept = std::ranges::find(actor->character.items, id, &d2d::d2s::Item::id); kept != actor->character.items.end()) tome_add(*kept);
                    for (auto& item : spilt) loot.place(std::move(item), actor->player.x, actor->player.y, now_ms);
                }
                item_drop_event(dropped_code);                       // event 5 (0x543db0)
                cues.cue(d2d::rules::sound_ids::kCursorPointDrop, now_ms, actor->player.x, actor->player.y);
            }
            return;
        }
        if (const auto* to_grid = std::get_if<cmd::ToGrid>(&command)) {   // 0x54b0f0
            const auto* layout = to_grid->panel == d2d::d2s::item_panel::kInventory ? &game_data->inv_layout[std::size_t(cls)] : to_grid->panel == d2d::d2s::item_panel::kCube ? &game_data->cube_layout
                          : to_grid->panel == d2d::d2s::item_panel::kStash ? &game_data->stash_layout[actor->character.expansion ? 1 : 0] : nullptr;
            if (actor->held && layout) {
                const auto sound = item_sound(*game_data, *actor->held, false);
                if (d2d::rules::put_in_grid(tables, actor->character.items, actor->held, to_grid->panel, layout->cols, layout->rows, to_grid->col, to_grid->row)) {
                    sound_cue(sound);
                    // A swap (FUN_00561b00): the covered item out, the put one in, on any page.
                    // A put on a free spot (FUN_00560200): in, but not on the stash's page (0x56039b).
                    const auto& put = actor->character.items.back();
                    if (actor->held) { tome_remove(*actor->held); tome_add(put); }
                    else if (put.panel != d2d::d2s::item_panel::kStash) tome_add(put);
                }
            }
            return;
        }
        // Refused, the class says so (FUN_00490fc0 and the other body-slot
        // handlers -> FUN_004cb9c0): "can't use this yet" (voice 0x14) when
        // only the stats / level are short, else "impossible" (0x13).
        if (const auto* from_bag = std::get_if<cmd::EquipFromBag>(&command)) {
            const auto found = std::ranges::find(actor->character.items, from_bag->item, &d2d::d2s::Item::id);
            if (found != actor->character.items.end() && !actor->held) {
                const auto sound = item_sound(*game_data, *found, false);
                const int level_needed = required_level(*game_data, *found, cls);
                const auto& layout = game_data->inv_layout[std::size_t(cls)];
                if (d2d::rules::equip_from_bag(tables, actor->character.items, actor->held, from_bag->item,
                                               wearer(*game_data, cls, actor->character.items, actor->character.stats), level_needed, layout.cols, layout.rows,
                                               &actor->kept_weapon))
                    sound_cue(sound);
            }
            return;
        }
        // 0x54ad90, 0x54ae30, 0x54af50, 0x54b030: worn, swapped, other hand.
        if (const auto* to_body = std::get_if<cmd::ToBody>(&command)) {
            if (actor->held && to_body->slot >= d2d::d2s::body_location::kFirst && to_body->slot <= d2d::d2s::body_location::kLast) {
                const auto sound = item_sound(*game_data, *actor->held, false);
                const int level_needed = required_level(*game_data, *actor->held, cls);
                const auto& layout = game_data->inv_layout[std::size_t(cls)];
                if (d2d::rules::equip(tables, actor->character.items, actor->held, to_body->slot, wearer(*game_data, cls, actor->character.items, actor->character.stats), level_needed,
                                      layout.cols, layout.rows, &actor->kept_weapon)) {
                    sound_cue(sound);
                    if (to_body->slot == d2d::d2s::body_location::kBelt) spill_belt(now_ms);   // FUN_00560f00
                }
                else {                                                           // refused (code 0): equip left it in hand
                    // FUN_00490780 retries without the requirements: passing, voice 0x14,
                    // else 0x13 (no room for the other hand's item too).
                    const auto& put = *actor->held;
                    const bool short_of_stats = !d2d::rules::can_wear(tables, put, to_body->slot, wearer(*game_data, cls, actor->character.items, actor->character.stats), level_needed)
                        && d2d::rules::can_wear(tables, put, to_body->slot, { cls, std::numeric_limits<int>::max(), std::numeric_limits<int>::max(), std::numeric_limits<int>::max() });
                    class_cue(short_of_stats ? "cantuseyet" : "impossible_1", now_ms);
                }
            }
            return;
        }
        if (const auto* to_book = std::get_if<cmd::ScrollToBook>(&command)) {   // FUN_0055ef20
            // FUN_00549350: a book the player carries (FUN_00549220). Its branch for a
            // book on the ground (mode 3, in reach) has no d2d sender: the UI never asks.
            const auto book = std::ranges::find(actor->character.items, to_book->book, &d2d::d2s::Item::id);
            if (actor->held && book != actor->character.items.end() && d2d::rules::tome_takes(tables, *actor->held, *book)) {
                ++book->quantity;
                tome_apply(d2d::rules::tome_delta(tables, actor->tomes, *book, 1));   // FUN_0055c070(1) on the book (EAX, 0x55f0e7)
                actor->held.reset();
            }
            return;
        }
        if (const auto* stack = std::get_if<cmd::Stack>(&command)) {          // FUN_0054b300 -> FUN_0055e7c0 (itemmode.md)
            // FUN_00549220: the target is the player's own. The client's click plays the
            // held item's dropsound (0x490749 -> FUN_004c1d60).
            const auto target = std::ranges::find(actor->character.items, stack->item, &d2d::d2s::Item::id);
            if (actor->held && target != actor->character.items.end() && d2d::rules::stack_takes(tables, *actor->held, *target)) {
                item_cue(*actor->held, false);
                const auto* held_info = d2d::rules::info_of(tables, *actor->held);
                const auto* target_info = d2d::rules::info_of(tables, *target);
                const bool books = held_info && target_info && held_info->type == "book" && target_info->type == "book";   // FUN_0062b400 both 0x12
                const int had = std::max(target->quantity, 0);
                d2d::rules::stack_onto(tables, *target, actor->held);   // FUN_0055e590
                if (books) tome_apply(d2d::rules::tome_delta(tables, actor->tomes, *target, std::max(target->quantity, 0) - had));   // FUN_0055c070 with what moved
            }
            return;
        }
        if (const auto* to_cube = std::get_if<cmd::ToCube>(&command)) {      // FUN_0054b790 -> FUN_005628c0
            // The client's click plays the cube's dropsound (0x490600: FUN_004c1d60 of the cube).
            // put_in_cube's with_player (FUN_005678a0) is false: a type-0 interaction is only a
            // trade's start between players (FUN_00566e60), which d2d's World has none of (tick.cpp,
            // hand_out_announced).
            const auto cube = std::ranges::find(actor->character.items, to_cube->cube, &d2d::d2s::Item::id);
            const std::string sound = cube != actor->character.items.end() ? item_sound(*game_data, *cube, false) : std::string{};
            if (d2d::rules::put_in_cube(tables, actor->character.items, actor->held, to_cube->cube, game_data->cube_layout.cols, game_data->cube_layout.rows)) {
                sound_cue(sound);
                tome_add(actor->character.items.back());   // FUN_00560200, page 3: FUN_0055c270
            }
            return;
        }
        if (const auto* socket = std::get_if<cmd::Socket>(&command)) {        // FUN_00562660
            // FUN_005491b0: the target is the player's own, stored or worn (mode 0 or 1).
            const auto target = std::ranges::find(actor->character.items, socket->item, &d2d::d2s::Item::id);
            if (actor->held && target != actor->character.items.end() && (target->location == d2d::d2s::item_location::kStored || target->location == d2d::d2s::item_location::kEquipped)
                && d2d::rules::takes_socket(tables, *actor->held, *target)) {
                actor->held->location = d2d::d2s::item_location::kSocketed;
                actor->held->column = int(target->socketed_items.size());
                actor->held->row = actor->held->panel = 0;
                target->socketed_items.push_back(std::move(*actor->held));
                actor->held.reset();
                d2d::rules::make_runeword(tables, *target, ladder_runewords && !hosted_quests);   // joined to a game.exe host: it makes none
                d2d::rules::replenish_arm(tables, *target);   // 0x56282c / 0x562835: what the socket added may replenish it
                const auto& type = tables.item_info.at(target->socketed_items.back().code).type;   // misc.txt's usesound by kind
                cues.cue(d2d::rules::type_is(tables, type, "rune") ? "item_rune" : d2d::rules::type_is(tables, type, "jewl") ? "item_jewel" : "item_gem", now_ms, actor->player.x, actor->player.y);
            }
            return;
        }
        if (const auto* auto_belt = std::get_if<cmd::AutoBelt>(&command)) {   // FUN_0054d520: nothing in hand
            const auto& belt = game_data->belts[std::size_t(belt_index(*game_data, actor->character.items))];
            // It moves the item from the bags to the belt with no FUN_0055c270 or FUN_0055c6e0: the count stays.
            if (!actor->held) (void)d2d::rules::auto_belt(tables, actor->character.items, auto_belt->item, belt.boxes);
            return;
        }
        if (const auto* to_belt = std::get_if<cmd::ToBelt>(&command)) {   // 0x54b3e0, 0x54b4e0: a box, a swap
            const auto& belt = game_data->belts[std::size_t(belt_index(*game_data, actor->character.items))];
            if (actor->held && to_belt->box >= 0 && to_belt->box < belt.boxes) {
                const auto sound = item_sound(*game_data, *actor->held, false);
                if (d2d::rules::put_in_belt(tables, actor->character.items, actor->held, to_belt->box, belt.boxes)) {
                    sound_cue(sound);
                    if (actor->held) tome_remove(*actor->held);   // a swap (FUN_0055eb30): the covered one out, then in
                    tome_add(actor->character.items.back());      // FUN_0055e9b0 / FUN_0055eb30: FUN_0055c270
                }
            }
            return;
        }
        if (deal(command, now_ms)) {
            if (actor->store.npc >= 0 && !actor->store.gamble) {   // what the trade left in the vendor's stock
                auto& stock = stocks[{ level->id, actor->store.npc }];
                const bool restock = stock.restock;                                    // marked while they traded
                stock = actor->store;
                stock.restock = restock;
            }
            return;
        }
        // Busy (a ghost, dead, only walks: the tick lets nothing else through), but for a sequence with a
        // seqinput (FUN_0057edd0 -> FUN_0057ed90) from that frame on, when the client's FUN_00464600 sends
        // a click (Fight::press_open, asked here: the commands that come mid-mode still say the button's
        // held, tick.cpp): the new mode cuts it, a held breath's next cast aside.
        if (actor->pmode >= 0 && !actor->ghost) {
            if (!fight.sequence_open() || !fight.press_open(now_ms)) return;
            const auto* again = std::get_if<cmd::UseSkill>(&command);
            const auto* again_row = again ? game_data->skills.get(again->skill) : nullptr;
            const bool breath = again_row && channelled(*again_row) && actor->swing_skill == again->skill
                             && actor->channel == again->skill && now_ms < actor->burning;
            // A charged entry that's gone starts nothing (below), so it cuts nothing either: the sequence plays on.
            if (again && again->item >= 0 && std::ranges::none_of(charged_skills(actor->character.items), [&](const ChargedSkill& had) {
                    return had.item == again->item && had.skill == again->skill; }))
                return;
            if (!breath) fight.cut_sequence(now_ms);
        }
        const bool in_moor = !in_town(level);
        auto walk_to = [&](float x, float y, bool fresh) {
            actor->target_x = x; actor->target_y = y;
            actor->player.walking = true;
            actor->interact_npc = -1;
            if (fresh) actor->take_portal = actor->take_corpse = -1;
            if (!fresh) return;
            // A fresh move to the current position is the controller's stop.
            // Do not re-path to a subtile centre and turn on release (UX decision).
            if (x == actor->player.x && y == actor->player.y) {
                actor->player.walking = false;
                actor->player.path.clear();
                actor->attack_mon = actor->attack_player = actor->pick_item = actor->take_warp = -1;
                return;
            }
            actor->player.path.clear();                                             // a click: a new path (FUN_006503f0 re-plans only a moved unit's); 0x461840
            actor->walk_pending = true;                                             // FUN_00548a50 sets it with the walk (LAB_00641f37)
            actor->attack_mon = actor->attack_player = actor->pick_item = -1;
            actor->take_warp = -1;                                                  // a click on a warp: go through it
            for (std::size_t i = 0; i < level->warps.size(); ++i)
                if (warp_clicked(level->warps[i], x, y)) actor->take_warp = int(i);
            if (actor->take_warp >= 0) {                                            // toward its tile unit (FUN_00548a50)
                const auto& warp = level->warps[std::size_t(actor->take_warp)];
                actor->target_x = warp.unit_x;
                actor->target_y = warp.unit_y;
                // In reach the client sends 0x13 with no walk (LAB_00462010) and
                // FUN_00548b00 takes it at once (LAB_00548c32): use_warp, this tick.
                if (warp_close(warp, actor->player.x, actor->player.y)) {
                    actor->player.walking = false;
                    actor->walk_pending = false;
                }
            }
        };
        if (const auto* move = std::get_if<cmd::Move>(&command)) { actor->raising = -1; walk_to(move->x, move->y, move->fresh); return; }
        if (const auto* use = std::get_if<cmd::UseSkill>(&command); use && use->skill == kResurrectSkill) {   // co-op: up to the body, then the channel
            const auto lying = std::ranges::find_if(players, [&](const auto& other) { return other->id == use->unit && other->body && other->body->level == level; });
            if (lying == players.end() || fight.dead()) return;
            actor->raising = use->unit;
            walk_to((*lying)->body->x, (*lying)->body->y, true);
            return;
        }
        if (std::holds_alternative<cmd::UseSkill>(command)) actor->raising = -1;
        if (const auto* pickup = std::get_if<cmd::Pickup>(&command)) {                  // walk to it, pick it up; 0x54aad0
            const int ground_index = loot.index_of(pickup->item);
            if (ground_index < 0) return;
            walk_to(loot.ground[std::size_t(ground_index)].x, loot.ground[std::size_t(ground_index)].y, true);
            actor->pick_item = pickup->item;
            actor->pick_to_cursor = pickup->to_cursor;
            return;
        }
        if (const auto* interact = std::get_if<cmd::Interact>(&command)) {               // walk to it; operate or talk on arrival; 0x54aa90
            actor->raising = -1;
            if (interact->npc <= -3000 && interact->npc > -3000 - int(actor->corpses.size())) {   // one's corpse (-3000 - k)
                const auto& body = actor->corpses[std::size_t(-3000 - interact->npc)];
                if (body.level != level) return;
                walk_to(body.x, body.y, true);
                actor->take_corpse = -3000 - interact->npc;
                return;
            }
            if (interact->npc <= -2000 && interact->npc > -2000 - int(portal.size())) {                       // a town portal (the client names them -2000 - k)
                const auto& entry_portal = portal[std::size_t(-2000 - interact->npc)];
                if (entry_portal.level != level) return;
                walk_to(entry_portal.x, entry_portal.y, true);
                if (now_ms < actor->just_portaled_until && portal_object(std::size_t(-2000 - interact->npc)) == 59) return;   // FUN_00461890
                actor->take_portal = -2000 - interact->npc;
                return;
            }
            if (std::size_t(interact->npc) >= level->npcs.size()) return;
            const auto& npc = level->npcs[std::size_t(interact->npc)];
            const auto& state = npc_states[std::size_t(interact->npc)];
            const float npc_x = npc.path.empty() ? npc.x : state.x, npc_y = npc.path.empty() ? npc.y : state.y;
            walk_to(npc_x, npc_y, true);
            const bool menu = std::ranges::any_of(kNpcMenus, [&](const NpcMenu& menu_entry) { return menu_entry.hc_idx == npc.hc_idx; });
            const bool usable = is_door(npc.operate_fn) || npc.operate_fn == d2d::rules::operate_fn::kWell || npc.operate_fn == d2d::rules::operate_fn::kMoldyTome || (operable(npc.operate_fn) && !npc.preoperated && !operated.contains({ level, interact->npc }));
            if (npc.operate_fn == d2d::rules::operate_fn::kStash || npc.operate_fn == d2d::rules::operate_fn::kWaypoint || npc.operate_fn == d2d::rules::ToolsQuest::kStand || usable || quest_object(npc.operate_fn) || (npc.root == "monsters" && menu)) actor->interact_npc = interact->npc;
            return;
        }
        auto use_skill = std::get<cmd::UseSkill>(command);
        // Native direct input carries its own policy; pointer commands never enter here.
        // A spot that isn't finite, or is farther off than any level (Fight::start_sight_open's bound), goes nowhere.
        constexpr float kFarCells = 65536.f;
        if (use_skill.direct && !(std::abs(use_skill.x) <= kFarCells && std::abs(use_skill.y) <= kFarCells)) return;
        if (direct_casts && use_skill.direct) {
            const auto* row = game_data->skills.get(use_skill.skill);
            if (row && (self_cast(*row) || row->srvdofunc == ServerDoFunction::kNova || row->srvdofunc == ServerDoFunction::kWarCry
                || row->srvdofunc == ServerDoFunction::kStaticField || row->srvdofunc == ServerDoFunction::kStateAroundCaster)) {
                use_skill.x = actor->player.x; use_skill.y = actor->player.y;
                use_skill.unit = -1; use_skill.unit_type = 1;
            }
        }
        // A charged entry's cast (UseSkill::item): only while the entry is
        // there, its item active with charges left (FUN_00647840; a client
        // with none starts nothing, FUN_004c6140). Its level and cost go
        // with the cast, so they change only between casts; a queued attack
        // keeps its own (attack_charge), which start_swing takes up.
        ChargedSkill entry;
        if (use_skill.item >= 0) {
            const auto entries = charged_skills(actor->character.items);
            const auto found = std::ranges::find_if(entries, [&](const ChargedSkill& had) { return had.item == use_skill.item && had.skill == use_skill.skill; });
            if (found == entries.end()) {
                if (actor->pmode < 0) actor->item_charge = {};
                if (actor->attack_charge.item == use_skill.item) { actor->attack_mon = actor->attack_player = -1; actor->attack_charge = {}; }   // a held attack from it stops
                return;
            }
            entry = *found;
        }
        if (actor->pmode < 0) actor->item_charge = entry;
        const auto* skill = game_data->skills.get(use_skill.skill);
        // A player named (unit_type 0) is struck when they're the actor's foe (FUN_00554200: two players go to
        // FUN_0055b300(attacker, struck, 8), the attacker's relation): a melee attack walks up and swings at
        // them (Fight::engage, Fight::hit_player); a missile or a spot skill goes at their spot, as at a
        // monster's, and the missile strikes them (Fight::player_missile_hits).
        const int monster_index = use_skill.unit_type == 1 ? fight.monster_index(use_skill.unit) : -1;
        Fight::Hero* const struck_player = use_skill.unit_type == 0 ? fight.hero_of(use_skill.unit) : nullptr;
        const bool pvp = struck_player && fight.may_strike(*struck_player);
        const int queued_player = std::exchange(actor->attack_player, -1);
        // A converted monster is the player's side: the cursor never picks it, so no attack.
        // FUN_00467a10 gives a converted monster as a null target, so the click walks (attacks in
        // place with shift) and a held attack never targets it (cursor-units.md "The click's own
        // path"); the hover is FUN_00465c60's.
        const auto* target = monster_index >= 0 ? &fight.monsters[std::size_t(monster_index)] : nullptr;
        // 0x4c58a0: the client's: no skill at a dead target but a corpse skill.
        const bool live = target && target->targetable() && !target->ally_not_interact(*game_data, level->id);
        // Shift held at a monster or a hostile player out of reach: a melee skill swings where the player stands
        // and nothing walks (the branch below).
        const auto out_of_reach = [&](float at_x, float at_y) { return std::hypot(at_x - actor->player.x, at_y - actor->player.y) > kMeleeReach; };
        const bool stand_out_of_reach = use_skill.stand && skill && !fight.missile_skill(*skill) && !fight.spot_skill(*skill) && !moving_skill(*skill)
                                        && ((live && out_of_reach(target->unit.x, target->unit.y)) || (pvp && out_of_reach(struck_player->player.x, struck_player->player.y)));
        // The attack this command starts or queues; one that starts none (a self-cast) leaves the queued one's as it was.
        const auto own_attack = [&](int attack_id, const ChargedSkill& charge) {
            actor->attack_skill = attack_id;
            actor->attack_charge = charge;
            actor->attack_pad = use_skill.pad;
        };
        // Attack at a spot (the click's FUN_00461700(0) -> C->S 0x05 / 0x08 -> FUN_00549ad0): its start
        // (srvstfunc 1, FUN_0056ca40) asks for no target, only a bow's ammo, so the player swings where
        // it stands, turned to the spot; the do (FUN_0056f070) has no unit to hit. A bow's or a thrown
        // weapon's goes as its missile (cast_missile). Only with no unit named: the client's null target
        // (the ground, shift); a held click on a converted monster walks (cursor-units.md). A shift-click's
        // monster beside the player (Skills.txt SearchEnemyXY, FUN_00467660) comes named: the client picks it.
        // Another melee skill at a spot isn't swung: FUN_0056f640 refuses a skill whose start returns 0, and
        // starts 32 (FUN_005d7ea0: Bash, Stun, Concentrate, Conversion), 35 (FUN_005cfe10: Vengeance), 39
        // (FUN_005d97f0: Berserk), 29 (FUN_005ce790: Sacrifice), 10 (FUN_005db020: Lightning Strike) and 5
        // (FUN_005da8f0: Jab, nothing but that test) return 0 with no target (FUN_00553540).
        // Zeal's start (37, FUN_005daf40) takes a foe in reach instead (FUN_0056bd10, flags 0x20003, the last
        // id -1: the lowest), and with none returns 0 too: zeal_spot.
        // A melee skill with no start (srvstfunc 0: Smite, Double Swing, Frenzy, Hunger) has nothing to refuse
        // it: FUN_0056f640 runs it at the spot, swung at nothing (its do finds no unit): none_spot.
        const auto attack_spot = [&] {
            const auto* attack = game_data->skills.get(0);
            actor->interact_npc = actor->pick_item = -1;
            if (attack && fight.missile_skill(*attack)) {
                if (fight.cast_missile(0, use_skill.x, use_skill.y, now_ms)) actor->player.walking = false;
                return;
            }
            if (actor->pmode >= 0 || fight.dead()) return;
            actor->attack_mon = actor->attack_player = -1;
            own_attack(0, {});
            actor->player.walking = false;
            fight.turn_toward(use_skill.x, use_skill.y);
            (void)fight.start_swing(now_ms);
        };
        const auto zeal_spot = [&] {
            actor->interact_npc = actor->pick_item = -1;
            actor->player.walking = false;
            actor->attack_mon = actor->attack_player = -1;
            if (actor->pmode >= 0 || fight.dead()) return;
            fight.other_target();                                                    // faces it, -1 with none in reach
            if (actor->attack_mon < 0) return;
            own_attack(use_skill.skill, entry);
            if (!fight.start_swing(now_ms)) actor->attack_mon = actor->attack_player = -1;
        };
        const auto none_spot = [&] {
            actor->interact_npc = actor->pick_item = -1;
            if (actor->pmode >= 0 || fight.dead()) return;
            actor->attack_mon = actor->attack_player = -1;
            own_attack(use_skill.skill, entry);
            actor->player.walking = false;
            fight.turn_toward(use_skill.x, use_skill.y);
            (void)fight.start_swing(now_ms);
        };
        const bool zeal = skill && skill->srvstfunc == ServerStartFunction::kRepeatedHit;
        // A held Inferno / Arctic Blast while it burns, at the ground or a unit (C->S 0x0f / 0x10, both on to
        // FUN_005809d0 and the skill's start): its next cast, from where the player stands (Fight::breath_again).
        if (skill && channelled(*skill) && actor->pmode >= 0 && actor->channel == use_skill.skill && now_ms < actor->burning) {
            if (fight.cast_missile(use_skill.skill, live ? target->unit.x : use_skill.x, live ? target->unit.y : use_skill.y, now_ms)) ++actor->pierce_idx;   // its ask passed: a packet
            return;
        }
        // FUN_004610c0 at the click (FUN_004625b0's calls), on the client before it sends; at a unit it
        // asks once in reach (FUN_00461c70, or the walk's end: start_swing). FUN_00467880 only picks the target.
        const int goes = live || (pvp && skill && !fight.missile_skill(*skill) && !fight.spot_skill(*skill)) ? use_skill.skill : fight.ask(use_skill.skill, now_ms);
        // Stat 0x148 + 1 for each skill packet the server takes (FUN_00549d00, 0x549fc0): none for a click
        // the ask refuses (no packet), one for Attack in its place (AttackNoMana) or a skill the server then
        // refuses in town (FUN_0056f640, after the packet).
        // A held click asks once a drawn frame in both: FUN_0044efa0 runs the hold (0x44f031..0x44f046) each pass,
        // FUN_004f6190 only sleeps a frame out to 5 ms, and FUN_00478350 exempts skill packets (0x05..0x11) from its
        // 200 ms repeat drop; so the count follows the frame rate, game.exe's too (deviations.md #16).
        if (goes == 0 && fight.potion_wielded()) return;     // FUN_004c5f30: no start, no packet
        if (goes >= 0) ++actor->pierce_idx;
        // Only direct input cancels a stale approach for an accepted location cast.
        // Charge and Leap Attack go at open ground for a controller without the host's option too: its hold places them. A mouse's, a key's and a finger's don't.
        const bool placed_move = use_skill.pad && skill && (skill->srvdofunc == ServerDoFunction::kCharge || skill->srvdofunc == ServerDoFunction::kLeapAttack);
        const bool direct = (direct_casts || placed_move) && use_skill.direct && use_skill.unit < 0 && use_skill.unit_type == 1
            && skill && !skill->passive && !skill->aura;
        // A leap that can't land there is refused below, and leaves the hero's walk and target as they were.
        const bool no_landing = direct && skill->srvdofunc == ServerDoFunction::kLeapAttack && level->unit_blocked(use_skill.x, use_skill.y);
        if (direct && !no_landing && goes == use_skill.skill && actor->pmode < 0) {
            actor->attack_mon = actor->attack_player = actor->interact_npc = actor->pick_item = -1;
            actor->player.walking = false;
            actor->player.path.clear();
        }
        if (goes != use_skill.skill) {
            // Attack in the skill's place goes at the spot; a refusal swings nothing.
            actor->attack_mon = actor->attack_player = -1;
            if (goes == 0 && use_skill.unit < 0) attack_spot();
        } else if (skill && !skill->in_town && !in_moor) {   // 0x462560
            if (fight.sound_rng(2)) class_cue("not_in_town_1", now_ms);
            else class_cue("not_in_town_2", now_ms);
        } else if (skill && self_cast(*skill)) {                                            // Holy Shield: where the player stands
            if (fight.cast(use_skill.skill, now_ms, std::pair{ use_skill.x, use_skill.y }, use_skill.unit, use_skill.unit_type)) { actor->player.walking = false; actor->interact_npc = -1; }
        } else if (skill && direct && (skill->srvdofunc == ServerDoFunction::kCharge || skill->srvdofunc == ServerDoFunction::kLeapAttack)) {
            if (no_landing) actor->attack_player = queued_player;
            if (actor->pmode >= 0 || no_landing) return;
            actor->move_x = use_skill.x; actor->move_y = use_skill.y;
            own_attack(use_skill.skill, entry);
            if (use_skill.x != actor->player.x || use_skill.y != actor->player.y)
                fight.turn_toward(use_skill.x, use_skill.y);
            (void)fight.start_direct_swing(now_ms);
        } else if (skill && skill->srvdofunc == ServerDoFunction::kWhirlwind && monster_index < 0) {                      // Whirlwind to that point (FUN_005d8f50)
            actor->move_x = use_skill.x; actor->move_y = use_skill.y;
            actor->attack_mon = actor->attack_player = -1;
            own_attack(use_skill.skill, entry);
            actor->interact_npc = actor->pick_item = -1;
            actor->player.walking = false;
            fight.turn_toward(actor->move_x, actor->move_y);
            (void)fight.start_swing(now_ms);
        } else if (skill && !live && (fight.missile_skill(*skill) || fight.spot_skill(*skill)) && (in_moor || skill->in_town)) {
            actor->interact_npc = actor->pick_item = -1;                                   // a missile, Teleport, Corpse Explosion at the spot
            const auto facing = actor->player.facing;
            // The start's line test runs from the unit the command names (FUN_0056d2c0), not the point sent.
            std::optional<std::pair<float, float>> sight;
            if (target) sight = std::pair{ target->unit.x, target->unit.y };
            else if (struck_player) sight = std::pair{ struck_player->player.x, struck_player->player.y };
            if (fight.cast_missile(use_skill.skill, use_skill.x, use_skill.y, now_ms, sight)) {
                if (pvp && (skill->srvdofunc == ServerDoFunction::kFistOfTheHeavens || skill->srvdofunc == ServerDoFunction::kGuidedMissile)) actor->cast_player = struck_player->id;
                if (skill->srvdofunc == ServerDoFunction::kFistOfTheHeavens) actor->attack_mon = -1;
                actor->player.walking = false;
                if (direct && use_skill.x == actor->player.x && use_skill.y == actor->player.y) actor->player.facing = facing;   // no turn at its own spot
            }
        } else if (skill && fight.summon_skill(*skill) && (in_moor || skill->in_town)) {   // Raise Skeleton: the corpse there
            // At a unit too: a summon's range is none, so it casts from where the player stands (no walk).
            // In town as any InTown skill (Skills +5 bit 0, FUN_0056f640's only town test): the golems,
            // the Valkyrie, the Druid's summons, the Shadows.
            actor->interact_npc = actor->pick_item = -1;
            // The unit a start may ask for (FUN_0056cc60 drops a dead or untargetable one): a live monster, or a
            // hostile player out of town. The cast goes to its spot (FUN_0056d2c0).
            const bool at_player = pvp && !in_town(level_of(static_cast<const Player&>(*struck_player)));
            const float at_x = live ? float(target->unit.x) : at_player ? float(struck_player->player.x) : use_skill.x;
            const float at_y = live ? float(target->unit.y) : at_player ? float(struck_player->player.y) : use_skill.y;
            if (fight.cast_summon(use_skill.skill, at_x, at_y, now_ms, use_skill.unit_type == 4 ? use_skill.unit : -1, live || at_player))
                actor->player.walking = false;
        } else if (skill && direct && !skill->passive && !skill->target_corpse && !skill->target_ally && !skill->target_pet
                   && skill->range == "h2h" && skill_built(*skill)) {
            if (actor->pmode >= 0) return;
            own_attack(use_skill.skill, entry);
            if (use_skill.x != actor->player.x || use_skill.y != actor->player.y)
                fight.turn_toward(use_skill.x, use_skill.y);
            (void)fight.start_direct_swing(now_ms);
        } else if (skill && !live && use_skill.skill == 0 && use_skill.unit < 0) {
            attack_spot();
        } else if (zeal && !live && use_skill.unit < 0) {
            zeal_spot();
        } else if (skill && !live && use_skill.unit < 0 && skill->srvstfunc == ServerStartFunction::kNone && skill->range == "h2h") {
            none_spot();
        } else if (pvp && !stand_out_of_reach && skill && !fight.missile_skill(*skill) && !fight.spot_skill(*skill) && !fight.summon_skill(*skill) && !self_cast(*skill)) {
            actor->target_x = use_skill.x; actor->target_y = use_skill.y;   // walk up to them, then attack
            actor->player.walking = true;
            actor->interact_npc = actor->pick_item = -1;
            actor->attack_mon = actor->attack_player = -1;
            actor->attack_player = struck_player->id;
            own_attack(use_skill.skill, entry);
        } else if (stand_out_of_reach) {
            // Shift held and the unit out of reach: a melee skill (FUN_00645460 1, h2h or a melee weapon's
            // both) swings where the player stands, at the click (FUN_00461c70: flag 0x20 -> FUN_00461700(0)),
            // and nothing walks; without shift FUN_00481030 walks to it. Attack's swing is attack_spot, a
            // melee skill with no start's none_spot (as at a ground click, FUN_0056f640); another skill's
            // isn't swung (its start refuses, above), but an earlier walk stops all the same,
            // and a queued pickup or interaction goes with it, as attack_spot's does (the skill takes their place).
            actor->attack_mon = actor->attack_player = -1;
            if (use_skill.skill == 0) attack_spot();
            else if (zeal) zeal_spot();
            else if (skill->srvstfunc == ServerStartFunction::kNone && skill->range == "h2h") none_spot();
            else {
                actor->interact_npc = actor->pick_item = -1;
                actor->player.walking = false;
            }
        } else if (live) {                                                   // walk up to it, then attack
            actor->target_x = use_skill.x; actor->target_y = use_skill.y;
            actor->player.walking = true;
            actor->interact_npc = actor->pick_item = -1;
            actor->attack_mon = monster_index;
            actor->attack_player = -1;
            own_attack(use_skill.skill, entry);
        }
    }

}  // namespace d2d::game
