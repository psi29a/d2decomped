// SPDX-License-Identifier: GPL-3.0-or-later
// The World (world.hpp): levels, warps, arrival, death, corpses and portals. The rest is in
// this directory.
#include "world.hpp"

#include "ai/units.hpp"
#include "character.hpp"
#include "cues.hpp"
#include "fight.hpp"
#include "gamedata.hpp"
#include "internal.hpp"
#include "inventory.hpp"
#include "item_text.hpp"
#include "level.hpp"
#include "log.hpp"
#include "npc.hpp"

#include <act1/cain.hpp>
#include <act1/den.hpp>
#include <act2/seven_tombs.hpp>
#include <act3/khalim.hpp>
#include <act5/eve.hpp>
#include <act5/rite.hpp>
#include <ai/fine_format.hpp>
#include <belt_column.hpp>
#include <click_spot.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <drlg.hpp>
#include <level_builder.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <object_ids.hpp>
#include <player_relations.hpp>
#include <points.hpp>
#include <quest.hpp>
#include <replenish.hpp>
#include <sound_ids.hpp>
#include <tome_count.hpp>
#include <town_npcs.hpp>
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
#include <iterator>
#include <memory>
#include <optional>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <vector>

namespace d2d::game {

namespace {

// The client's current skill (skill list +0x10, FUN_00620250): set as a skill
// starts (FUN_004c6140), cleared as its mode ends (FUN_00463390: the PlrMode
// classes at 0x711e08), so the swing's while it runs (Fight::skill_in_use).
// Does it have Skills.txt warp (FUN_004654c0's test)?
bool current_skill_warps(const GameData& game_data, const Fight& fight) {
    const auto* skill = fight.skill_in_use() ? game_data.skills.get(fight.actor->swing_skill) : nullptr;
    return skill && skill->warp;
}

// Where FUN_0056cf40 opens a portal's twin in `there`: its type 11 spawn tile + 3 subtiles (FUN_0061b060,
// Level::portal_spot), then the free spot round it for a size 3 (FUN_0064e7e0, mask 0xbe11: twin_spot); the
// map's centre if d2d found no spawn tile.
std::pair<float, float> twin_at(const Level& there) {
    if (there.portal_spot.first < 0) return { float(there.ds1.width()) / 2, float(there.ds1.height()) / 2 };
    const int width = there.ds1.width() * 5, height = there.ds1.height() * 5;
    const auto flags = [&](int sub_x, int sub_y) -> int {
        if (sub_x < 0 || sub_y < 0 || sub_x >= width || sub_y >= height || there.walk.empty()) return 0x27;
        return there.walk[std::size_t(sub_y) * std::size_t(width) + std::size_t(sub_x)];
    };
    const auto [spot_x, spot_y] = twin_spot(int(std::floor(there.portal_spot.first * 5)), int(std::floor(there.portal_spot.second * 5)), flags);
    return { (float(spot_x) + 0.5f) / 5, (float(spot_y) + 0.5f) / 5 };
}

}  // namespace

// Leaving the level: past its edge, collision and drawing already
// use the level next to it in the act (Level::nearby), so the player
// walks straight on; once they stand outside this map they belong to
// that level — everything moves by the offset between the two. A
// click toward a level the layout placed but d2d doesn't build yet
// (Cold Plains) is logged.
auto World::cross_level() -> void {
        const float world_x = float(level->world_x) + actor->target_x, world_y = float(level->world_y) + actor->target_y;
        bool known = level->inside(actor->target_x, actor->target_y);
        for (const auto& neighbour : level->nearby) known = known || neighbour.level->inside(actor->target_x - float(neighbour.dx), actor->target_y - float(neighbour.dy));
        if (!known)
            for (const auto& placement : game_data->layouts.layout_of(level->id))
                if (world_x >= float(placement.x) && world_y >= float(placement.y) && world_x < float(placement.x + placement.width) && world_y < float(placement.y + placement.height)
                    && std::ranges::find(not_there, placement.level) == not_there.end()) {
                    not_there.push_back(placement.level);
                    d2d::log::info("not implemented: level {} (the player headed there from level {})", placement.level, level->id);
                }
        if (level->inside(actor->player.x, actor->player.y)) return;
        for (const auto& neighbour : level->nearby) {
            if (!neighbour.level->inside(actor->player.x - float(neighbour.dx), actor->player.y - float(neighbour.dy))) continue;
            const float dx = float(neighbour.dx), dy = float(neighbour.dy);
            auto shift = [&](UnitState& unit) {
                unit.x -= dx; unit.y -= dy;
                unit.goal_x -= dx; unit.goal_y -= dy;
                for (auto& [step_x, step_y] : unit.path) { step_x -= dx; step_y -= dy; }
            };
            if (split_levels) {                          // stage 9: this player crosses (with the host's screen's party, if theirs); that level has its own turn
                Player* const mover = actor;
                std::vector<const UnitState*> movers;
                each_player([&](Player& player) {
                    if (&player != mover && (mover->own_screen || player.own_screen)) return;
                    shift(player.player);
                    movers.push_back(&player.player);
                    player.target_x -= dx; player.target_y -= dy;
                    if (player.merc) shift(player.merc->unit);
                    fight.pets_cross(level, neighbour.level, dx, dy);
                    player.events.push_back(ev::LevelChanged{ level, true });
                    player.interact_npc = -1;
                    drop_talker(player.id);                        // its talk: off the NPC's talkers
                    player.attack_mon = player.merc_target = -1;   // the monsters stay with the level left (Fight::enter)
                    for (auto& pet : player.pets) pet.target = -1;
                    act1_enter(*level, *neighbour.level); act2_enter(*level, *neighbour.level); act3_enter(*level, *neighbour.level); act4_enter(*level, *neighbour.level); act5_enter(*level, *neighbour.level);
                    player.on_level = neighbour.level;
                    owe_returns(*neighbour.level);
                    d2d::log::info("{}: level {} at ({:.1f}, {:.1f})", player.character.name, level_name(*neighbour.level), player.player.x, player.player.y);
                });
                fight.monsters_cross(neighbour.level, dx, dy, movers);   // those after them come along, to its turn
                return;
            }
            each_player([&](Player& player) {            // the party crosses together (one screen, one level)
                shift(player.player);
                player.target_x -= dx; player.target_y -= dy;
                if (player.merc) shift(player.merc->unit);
                fight.pets_cross(level, neighbour.level, dx, dy);
                player.events.push_back(ev::LevelChanged{ level, true });
                player.interact_npc = -1;
                drop_talker(player.id);
            });
            fight.monsters_cross(neighbour.level, dx, dy);   // before enter: they join the next level's list
            const Level* from = level;
            level = neighbour.level;
            fight.enter(level);
            loot.enter(level);
            leave_town(from);
            each_player([&](Player&) { owe_returns(*level); });
            swap_npcs(from);
            d2d::log::info("level: {} at ({:.1f}, {:.1f})", level_name(*level), float(actor->player.x), float(actor->player.y));
            return;
        }
    }

// Stage 9: the acting player leaves for `destination` alone, mid turn; the
// level stays in for the others on it, and theirs comes in on its own turn
// (swap_to). What arrive does for the level itself (its rooms, objects,
// doors) happens there and in that turn's tick.
auto World::go_alone(const Level* destination, float arrive_x, float arrive_y, const char* how) -> void {
        Player* const mover = actor;
        const Level* from = mover->on_level ? mover->on_level : level;   // theirs (a debug goto acts between turns)
        // A player with a screen of their own goes alone; the host's screen's
        // party goes together (one screen, as bring_party), round the mover.
        std::vector<Player*> travellers{ mover };
        if (!mover->own_screen)
            for (auto& player : players) if (player.get() != mover && !player->own_screen && here(*player)) travellers.push_back(player.get());
        static constexpr std::array<std::pair<float, float>, 4> kAround{ { { 1.f, 0.f }, { 0.f, 1.f }, { -1.f, 0.f }, { 0.f, -1.f } } };
        std::size_t around = 0;
        for (Player* traveller : travellers) {
            act_as(*traveller);
            const auto [near_x, near_y] = traveller == mover ? std::pair{ arrive_x, arrive_y } : std::pair{ arrive_x + kAround[around % 4].first, arrive_y + kAround[around % 4].second };
            if (traveller != mover) ++around;
            const auto [free_x, free_y] = destination->nearest_free(near_x, near_y);
            if (d2d::rules::level_ids::act_of(destination->id) != d2d::rules::level_ids::act_of(from->id)) act_change();
            fight.pets_relocate(from, destination, free_x, free_y, now);
            actor->events.push_back(ev::LevelChanged{ from, true, true, current_skill_warps(*game_data, fight) });
            act1_enter(*from, *destination); act2_enter(*from, *destination); act3_enter(*from, *destination); act4_enter(*from, *destination); act5_enter(*from, *destination);   // swap_npcs' hooks, theirs alone
            if (const int to_act = d2d::rules::level_ids::act_of(destination->id); to_act != d2d::rules::level_ids::act_of(from->id)) {
                set_act(to_act);
                actor->player.client_seeded = false;         // its client unit made anew in the new act (make_client_players)
            }
            if (destination != from) owe_returns(*destination);
            actor->on_level = destination;
            actor->player.x = free_x; actor->player.y = free_y;
            actor->player.walking = false; actor->player.path.clear();
            actor->target_x = free_x; actor->target_y = free_y;
            actor->player.goal_x = actor->target_x; actor->player.goal_y = actor->target_y;   // the path's SP3 with it (Hero::target_x)
            actor->warp_spot = { int(std::floor(free_x * 5)), int(std::floor(free_y * 5)) };
            actor->interact_npc = actor->pick_item = actor->take_warp = actor->take_portal = -1;
            actor->attack_mon = actor->merc_target = -1;     // the level's monsters stay behind (Fight::enter): an index into another level's isn't a target
            for (auto& pet : actor->pets) pet.target = -1;
            actor->store = {};                               // a trip ends the trade (leave_town); the town's stock stays for those still in it
            drop_talker(actor->id);                          // and its talk: off the NPC's talkers; 0x536b50
            if (destination->id == d2d::rules::DenQuest::kDen) den.enter_den(quests());
            d2d::log::info("{}: level {} at ({:.1f}, {:.1f}), through {} from {}", actor->character.name, level_name(*destination), free_x, free_y, how, level_name(*from));
        }
        act_as(*mover);
        if (in_town(from) && from != destination) town_left(*from);
    }

// Stage 9: `destination`'s turn: its NPCs, monsters, missiles and floor in,
// the last level's kept (no one's level change: nobody moved).
auto World::swap_to(const Level* destination) -> void {
        if (destination == level) return;
        const Level* from = level;
        level = destination;
        fight.take_turn(level);
        loot.enter(level);
        swap_npc_states(from);
    }

auto World::level_name(const Level& level) -> const char* {
        return !level.name.empty() ? level.name.c_str() : level.id == d2d::rules::level_ids::kRogueEncampment ? "Rogue Encampment" : "?";   // Levels.txt LevelName
    }

// A joined game's swing at a host monster (apps/d2d netgame): the
// player turns to (x, y) and plays the skill's swing; no monster here to
// hit, the host resolves it (Fight's hits guard on attack_mon < 0).
auto World::display_swing(int skill, float x, float y, std::uint32_t now_ms) -> void {
        if (actor->pmode >= 0 || fight.dead()) return;
        actor->attack_mon = actor->attack_player = -1;
        actor->attack_skill = skill;
        actor->attack_charge = {};                    // the host spends the charge; this swing is for show
        actor->interact_npc = actor->pick_item = actor->take_warp = -1;
        actor->player.walking = false;
        fight.turn_toward(x, y);
        fight.start_swing(now_ms, true);
    }

// Taking a warp (a cave mouth): a click by one walks there; close to
// it, the player goes to the level it leads to and stands at that
// level's warp back, at its ExitWalk. Everything with the player
// (merc, pets) comes along; the automap and monsters are the new level's.

// Close (FUN_00548b00 case 5): warp_close, tested when the click comes
// and when the walk ends (LAB_00580e73), not on the way; a click
// further off walks toward its tile unit (drlg.md "Taking a warp").
auto World::use_warp() -> void {
        if (actor->take_warp < 0 || std::size_t(actor->take_warp) >= level->warps.size()) return;
        const auto warp = level->warps[std::size_t(actor->take_warp)];
        if (!warp_close(warp, actor->player.x, actor->player.y)) {
            if (!actor->player.walking) actor->take_warp = -1;                                // stopped short
            return;
        }
        // In reach on the way: FUN_00548b00 asks when the walk ends (FUN_00580c20,
        // LAB_00580e73), so the walk goes on to its path's end first.
        if (actor->player.walking) return;
        actor->take_warp = -1;
        if (host_warps) return;
        travel_warp(warp);
    }

auto World::travel_warp(const LevelWarp& warp) -> void {
        // FUN_005550b0 0x5551f1: no trip and no sound while a quest holds the way (the Ancients' fight, off the Summit).
        if (d2d::rules::quest_blocks_warp(level->id, warp.destination,
                                          { .tomb_shut = tombs.open && !tombs.lair_open, .orb_whole = !fight.spawning.orb_smashed, .ancients_up = rite.open && !rite.done, .baal_out = !eve.baal_in })) {
            d2d::log::info("a quest keeps the way to level {} shut", warp.destination);
            return;
        }
        // The sewers' stairs down (a3q2's, FUN_0059d9d0 -> FUN_005550b0): shut
        // till the lever's opened them, or once Khalim's Will's done.
        if (level->id == d2d::rules::level_ids::kKurastSewersLevel1 && warp.destination == d2d::rules::level_ids::kKurastSewersLevel1 + 1 && !khalim.stairs_open) {
            d2d::log::info("the stairs are shut");
            return;
        }
        const Level* destination = game_data->level(warp.destination);                               // built by now, or waited for
        if (!destination || destination->ds1.width() == 0) {
            d2d::log::info("not implemented: level {} (a warp from level {})", warp.destination, level->id);
            return;
        }
        // FUN_005550b0: the other side's warp tile unit (FUN_006195a0), the
        // free spot nearest it, then a walk of its LvlWarp ExitWalk from there.
        // The tile's linked (FUN_0066c220) to the other side's k-th slot back
        // here, k its own rank among its row's slots there; none placed: the
        // lowest slot back that is.
        // Several tiles of one slot: the first room of its list, newest first
        // (FUN_0066ab00), then the first warp unit of its room, newest first
        // (FUN_006195a0 on room +0x74). level->warps runs room by room as built,
        // each room's in its tile walk (FUN_0066e1c0): the last one listed.
        const auto paired = std::find_if(destination->warps.rbegin(), destination->warps.rend(), [&](const Level::Warp& other) { return other.destination == level->id && other.pair == warp.pair; });
        auto back = paired == destination->warps.rend() ? destination->warps.end() : std::prev(paired.base());
        if (back == destination->warps.end())
            for (auto it = destination->warps.begin(); it != destination->warps.end(); ++it)
                if (it->destination == level->id && (back == destination->warps.end() || it->slot <= back->slot)) back = it;
        const float arrive_x = back == destination->warps.end() ? float(destination->ds1.width()) / 2 : back->unit_x;
        const float arrive_y = back == destination->warps.end() ? float(destination->ds1.height()) / 2 : back->unit_y;
        const auto landing = warp_arrival(*destination, arrive_x, arrive_y);
        if (!landing) {
            d2d::log::info("no free spot within 49 subtiles of the warp unit in level {}: the warp is not taken", destination->id);
            return;
        }
        arrive(destination, landing->first, landing->second, "a warp");
        if (back != destination->warps.end()) {
            actor->target_x = actor->player.x + back->exit_x; actor->target_y = actor->player.y + back->exit_y;
            actor->player.walking = true;
        }
    }

// The players put in `destination` at the free spot nearest (arrive_x, arrive_y): the level brought up, then the
// pets and the party moved to where the player ends up (FUN_00554ea0, FUN_005754b0).
auto World::arrive(const Level* destination, float arrive_x, float arrive_y, const char* how) -> void {
        if (split_levels) { go_alone(destination, arrive_x, arrive_y, how); return; }
        const auto [free_x, free_y] = destination->nearest_free(arrive_x, arrive_y);
        if (d2d::rules::level_ids::act_of(destination->id) != d2d::rules::level_ids::act_of(level->id)) each_player([&](Player&) { act_change(); });
        actor->events.push_back(ev::LevelChanged{ level, true, true, current_skill_warps(*game_data, fight) });
        const Level* from = level;
        const int from_act = act();
        level = destination;
        leave_town(from);
        const bool new_act = act() != from_act;
        if (new_act) {                                // a new act (the caravan, a waypoint): its vendors stock anew; each save starts there
            stocks.clear();
            each_player([&](Player&) { set_act(act()); });   // the party crosses with the mover (bring_party below)
            actor->player.client_seeded = false;
        }
        if (from != level) each_player([&](Player&) { owe_returns(*level); });
        actor->player.x = free_x; actor->player.y = free_y;
        actor->player.walking = false; actor->player.path.clear();
        actor->target_x = free_x; actor->target_y = free_y;
        actor->player.goal_x = actor->target_x; actor->player.goal_y = actor->target_y;   // the path's SP3 with it (Hero::target_x)
        fight.footstep(int(std::floor(free_x * 5)), int(std::floor(free_y * 5)), now);   // an arrival is a footstep (FUN_00554ea0)
        actor->warp_spot = { int(std::floor(free_x * 5)), int(std::floor(free_y * 5)) };
        fight.enter(level);
        fight.rooms_up(*level, actor->player.x, actor->player.y, true);
        make_client_player(*actor);                // the others' once they've landed (below)
        act3_bind_new_bosses();
        init_new_objects();
        drop_new_gold();
        reopen_doors();
        std::tie(actor->player.x, actor->player.y) = level->nearest_free(actor->player.x, actor->player.y);   // off what the room just made
        // The pets and the party come to where the player ends up: FUN_00554ea0 finds its spot among the rooms'
        // objects, puts it there, then moves the pets (FUN_005754b0 with that spot). Moved before the rooms were up
        // they stayed inside what the rooms then made, and no path led out.
        fight.pets_relocate(from, level, actor->player.x, actor->player.y, now);
        bring_party(from, level, actor->player.x, actor->player.y, true);
        if (new_act) each_player([&, mover = actor](Player& player) { if (&player != mover) player.player.client_seeded = false; });
        make_client_players();                     // the others' client units are made where they land, not where they were
        loot.enter(level);
        ground_rooms_up();                         // before the arrival can pick up a kept item past its time
        swap_npcs(from);
        actor->interact_npc = actor->pick_item = actor->take_warp = actor->take_portal = -1;
        each_player([&](Player& player) { drop_talker(player.id); });   // the party's talks: off the NPCs' talkers (as go_alone)
        if (level->id == d2d::rules::DenQuest::kDen) den.enter_den(quests());
        d2d::log::info("level: {} at ({:.1f}, {:.1f}), through {} from {}", level_name(*level), free_x, free_y, how, level_name(*from));
    }

// Leaving for another act (FUN_0053acc0): in a classic game (+0x70 0) the pets die where they are and the merc with
// them; a disguise comes off in either.
auto World::act_change() -> void {
        fight.end_disguise(now);
        if (fight.game_expansion) return;
        fight.pets_die(now);
        if (actor->merc) fight.merc_lost();
    }

// The party left `from`: a town's vendors restock at their next
// opening (FUN_00537340).

// The party left `from` (FUN_005380d0 -> FUN_00537340: from one of the five
// towns, none left in it, FUN_00537230's last argument set): each vendor a
// trade has stocked (its record's +0x1c and +0x20) loses its stock
// (FUN_00536d10 -> FUN_00536580), rolled anew at the next opening. The
// party moves together, so the town is always left empty: the 4-minute
// restock (+0x27, players still in town) doesn't come up. A store still
// open ends with the trip (FUN_00555500, an interaction cut short), so no
// later deal saves the old stock back.
auto World::leave_town(const Level* from) -> void {
        if (!in_town(from) || from == level) return;
        for (auto& player : players) player->store = {};
        stocks.clear();
        kept_gambles.clear();                          // FUN_00536580 frees the record's gamble lists (+8) with its stock
    }

// FUN_00537230, a player gone from `town` (FUN_00537340 on foot or by a waypoint, FUN_00537580 out of the game): left
// empty, each stocked vendor's goods and its gamble lists go (FUN_00536580); with anyone still in it, a stock rolled
// over 240,000 ms ago is marked to be rolled anew at its next opening, and its clock starts over.
auto World::town_left(const Level& town, const Player* gone) -> void {
        const auto here_still = [&](const Player& player) { return &player != gone && level_of(player) == &town; };
        if (std::ranges::any_of(players, [&](const auto& player) { return here_still(*player); }) || std::ranges::any_of(elsewhere, [&](const Player* player) { return here_still(*player); })) {
            for (auto& [vendor, stock] : stocks)
                if (vendor.first == town.id && now - stock.filled_ms > 240000u) { stock.restock = true; stock.filled_ms = now; }
            return;
        }
        std::erase_if(stocks, [&](const auto& entry) { return entry.first.first == town.id; });
        std::erase_if(kept_gambles, [&](const auto& entry) { return std::get<0>(entry.first) == town.id; });
    }

// The save's act (its difficulty byte: 0x80 and the act in the low bits):
// game.exe starts the next game in that act's town.
auto World::set_act(int act) -> void {
        auto& difficulty = actor->character.header.difficulty[std::size_t(std::clamp(actor->character.header.active_difficulty(), 0, 2))];
        difficulty = std::uint8_t((difficulty & ~7) | 0x80 | act);
    }

// Each arrival in a town from another level (FUN_005380d0 -> FUN_00537340, not
// a game's start: FUN_005381f0 sets the client's room first) names the town's
// NPCs owed a return line, S->C 0x91 (FUN_00545100). Act 4's has none.
auto World::owe_returns(const Level& town) -> void {
        if (in_town(&town)) actor->returning = d2d::rules::NpcReturns::due(congrats(), d2d::rules::level_ids::act_of(town.id));
    }

// Dying (FUN_00580ec0 → FUN_00535ab0), killed by a monster:
// - experience (FUN_005359f0): DifficultyLevels DeathExpPenalty % of the
// 0x57f070: modes 0 and 0x11 do nothing.

//   level's span (0 / 5 / 10), never below the level's start + 1;
// - gold (FUN_005357d0): min(level, 20) % of carried and stashed gold,
//   in single player at most what leaves level x 500, and only from the
//   purse; the rest of the purse falls where the player dies
//   (FUN_00535510: one pile, FUN_0055a090 splits only past 2,000,000,000;
//   the player owns it), the purse is emptied, goldlost (175) is set
//   (Player::gold_lost: the death screen's line, FUN_00453100).
auto World::death_penalty(std::uint32_t now_ms) -> void {
        using namespace d2d::d2s;
        auto& stat_values = actor->character.stats.values;
        const int lvl = int(stat_values[kLevel]);
        const int difficulty = actor->character.header.active_difficulty();
        static constexpr int kDeathExp[3] = { 0, 5, 10 };
        actor->exp_lost = 0;
        // FUN_00535ab0 (0x535ac4..0x535adb) runs the experience penalty only when the killer is not a player unit (type 0, the
        // dying player too) and not a monster a player owns (FUN_0058f0d0): a player's kill, or a pet's, takes none.
        const bool owner_player = actor->killer.player_owned;   // classified when the life was lost (Fight::die), not from this tick's level-local hero list
        const bool player_unit_killer = actor->killer.kind == 0 || owner_player;
        if (!player_unit_killer && lvl > 1 && std::size_t(lvl) < game_data->exp_next.size()) {
            const auto low = game_data->exp_next[std::size_t(lvl - 1)], high = game_data->exp_next[std::size_t(lvl)];
            if (const auto loss = kDeathExp[std::clamp(difficulty, 0, 2)] * (high - low) / 100; loss > 0) {
                const auto experience = std::max(stat_values[kExp] - loss, low + 1);
                // The corpse is told the share (FUN_005359f0 0x535a63..0x535a6f), or when the share
                // reaches the level's start experience - start: the start + 1 it is left with is not taken off.
                actor->exp_lost = stat_values[kExp] - loss > low ? loss : std::max<std::int64_t>(stat_values[kExp] - low, 0);
                stat_values[kExp] = experience;
            }
        }
        const std::int64_t purse = stat_values[kGold], total = purse + stat_values[kGoldBank];
        std::int64_t lost = std::min(lvl, 20) * total / 100;
        if (total - lost < std::int64_t(lvl) * 500) lost = std::max<std::int64_t>(0, total - std::int64_t(lvl) * 500);
        lost = std::min(lost, purse);
        // Killed by a player (the killer of type 0, flag [ebp-8] at 0x535850): the loss itself drops (0x53590d), the
        // rest of the purse kept (FUN_00535510 takes the piles off it; the purse isn't zeroed: 0x535934 -> 0x5359b4).
        // Any other death drops what's left after the loss, which is gone, and empties the purse (0x5359a8).
        // A monster killer whose owner is a player (FUN_0058f0d0, 0x535861: another player's pet, Fight::pet_owner)
        // counts as that player. Gold keeps the lookup at penalty time (only the experience share uses the snapshot of die()).
        const bool by_player = (actor->killer.kind == 0 && actor->killer.id != actor->id) || (actor->killer.kind == 1 && fight.pet_owner(actor->killer.id) != nullptr);
        const std::int64_t dropped = by_player ? lost : purse - lost;
        if (dropped > 0 && !fight.remote_monsters) {          // a joined game: the host drops it (0x9c)
            const auto before = loot.ground.size();
            loot.put({ .code = "gld", .gold = int(dropped) }, actor->player.x, actor->player.y, 1, fight.spawning.game, now_ms);
            // 0x57f390: the pile its owner's.
            if (loot.ground.size() > before) loot.ground.back().owner = actor->id;   // FUN_00535510: the player's own
        }
        stat_values[kGold] = by_player ? d2d::rules::purse_after(purse - lost, lvl) : 0;
        actor->gold_lost = lost;
        d2d::log::info("died: {} experience and {} gold lost; {} gold on the ground", actor->exp_lost, lost, dropped);
    }

// The death played out (mode 0x11; FUN_0057fca0 → FUN_0057f700): a
// corpse where the player lies with what they wore and held, and 75% of
// the experience lost. They go on without it.
auto World::make_corpse(std::uint32_t now_ms) -> void {
        // With 16 corpses already (rules::death_makes_corpse) there is no new
        // one: FUN_0057f540 takes the item in hand, then each body slot's
        // item in slot order, onto the ground at the nearest free spot
        // (FUN_00555da0, FUN_00558aa0). No item event: that is the corpse's
        // (FUN_00543d80). The purse is already empty (death_penalty).
        if (!d2d::rules::death_makes_corpse(int(actor->corpses.size()))) {
            // 0x57f632..0x57f65f: the gold goes to 0 before its drop, which then refuses it (bugs.md 121): a
            // PvP death's purse (death_penalty) is lost.
            actor->character.stats.values[d2d::d2s::kGold] = 0;
            loot.enter(level);
            if (actor->held) { loot.place(std::move(*actor->held), actor->player.x, actor->player.y, now_ms); actor->held.reset(); }
            std::vector<d2d::d2s::Item> worn;
            for (auto item_it = actor->character.items.begin(); item_it != actor->character.items.end();)
                if (item_it->location == d2d::d2s::item_location::kEquipped) { worn.push_back(std::move(*item_it)); item_it = actor->character.items.erase(item_it); }
                else ++item_it;
            std::ranges::stable_sort(worn, {}, &d2d::d2s::Item::slot);
            for (auto& item : worn) loot.place(std::move(item), actor->player.x, actor->player.y, now_ms);
            return;
        }
        // The corpse goes on the end of the player's corpse list, flagged
        // (FUN_0063d470(inventory, id, 0, 1) at 0x57f894: what FUN_0063d5f0
        // counts), and its inventory names the player its owner (FUN_0063d430
        // at 0x57f8b5). Each body slot's item (0..12) goes on the corpse's
        // same body cell (FUN_0063bdb0 at 0x57f9d3: FUN_0063afd0, a slot below
        // 13) and joins its inventory (FUN_0063b210 at 0x57f9f9), worn still.
        Corpse corpse{ level, actor->player.x, actor->player.y, actor->player.dir, {}, actor->exp_lost * 75 / 100, fight.gfx() };
        for (auto item_it = actor->character.items.begin(); item_it != actor->character.items.end();)
            if (item_it->location == d2d::d2s::item_location::kEquipped) { corpse.items.push_back(std::move(*item_it)); item_it = actor->character.items.erase(item_it); }
            else ++item_it;
        // The item in hand goes first (FUN_0057f700's -1 pass: FUN_0057f4f0
        // clears the cursor, S->C 0x42), into the
        // corpse's own inventory grid (FUN_0063b950 on its inventory page,
        // mode 0, then FUN_0063b210 at 0x57f973): stored, at the empty grid's
        // first cell.
        if (actor->held) {
            auto& stored = *corpse.items.insert(corpse.items.begin(), std::move(*actor->held));
            stored.location = d2d::d2s::item_location::kStored; stored.panel = d2d::d2s::item_panel::kInventory;
            stored.slot = 0; stored.column = 0; stored.row = 0;
            actor->held.reset();
        }
        // Each item put on it raises event 4 with the corpse as its player (0x57f9c3).
        for (const auto& item : corpse.items) item_event(item.code, now_ms, true);
        actor->corpses.push_back(std::move(corpse));
    }

// Taking one's corpse (FUN_0057fb70): its experience back, then FUN_00562f30
// in two phases. Phase 1 repeats body slots 1..12 while one moved: an item
// short of its requirements (FUN_0062eaf0: rules::can_wear) stays on the corpse
// for the next pass so a later slot's +Str/+Dex can unlock it; one whose
// requirements pass goes to its slot (or the other side's, rules::corpse_slot,
// paired with the other hand's: FUN_0055f2d0), else straight to the inventory
// (FUN_005600a0). Phase 2 walks whatever remains (still-unwearable worn items
// and any cursor item): auto-equip (FUN_00562e00) and belt (FUN_0062bad0 /
// FUN_0063c790) first while one moved, then the inventory grid; what doesn't
// fit stays on the corpse. The corpse goes once it's empty.
// The experience comes back to the corpse's owner alone (FUN_0063d450 of its
// inventory against the taker's id); d2d's player takes only their own. A
// worn item reaches its slot as at the death (FUN_0063bdb0 0x56306d, then
// FUN_0063b210 0x56309b), a belt item by FUN_0063b210 at 0x563227.
// FUN_00562f30 answers 1 once nothing's left on the corpse ([EBP-8], set at
// 0x5631af, cleared by a refused item at 0x5631e7 / 0x563332), and the
// corpse leaves the list (FUN_0063d4e0(inventory, id, 1)) and is freed.
auto World::take_corpse_items(std::size_t corpse_index, std::uint32_t now_ms) -> void {
        using namespace d2d::d2s;
        namespace body = d2d::d2s::body_location;
        auto& corpse = actor->corpses[corpse_index];
        const auto had = item_ids_now();
        // The corpse's experience, when not 0, comes back as an award (0x57fbb6: FUN_0057eab0 -> FUN_0057e510):
        // lastexp, the cap and the level-up as a kill's (rules::gain_exp, Fight::gain_exp's effects).
        if (corpse.exp != 0) {
            const auto before = actor->character.stats;
            const auto save_class = std::size_t(std::clamp(actor->character.character_class, 0, 6));
            if (d2d::rules::gain_exp(actor->character.stats, corpse.exp, game_data->exp_next, game_data->class_gains[save_class], game_data->max_level)) {
                fight.levelled_up(before, now_ms);
                cues.cue(d2d::rules::sound_ids::kCursorLevelUp, now_ms, actor->player.x, actor->player.y);
            }
        }
        corpse.exp = 0;
        const auto& layout = game_data->inv_layout[std::size_t(actor->character.header.cls % 7)];
        const auto worn_in = [&](int slot) {
            return std::ranges::find_if(actor->character.items, [&](const Item& worn_item) {
                return worn_item.location == item_location::kEquipped && worn_item.slot == slot;
            });
        };
        const auto put_inventory = [&](const Item& src, bool replenish) -> bool {
            std::optional<Item> held_item = src;
            held_item->location = item_location::kStored;
            held_item->slot = 0;
            if (replenish) d2d::rules::replenish_arm(game_data->rules, *held_item);   // 0x563018 / 0x563022, once FUN_005600a0 has placed it
            std::vector<const Item*> inv;
            for (const auto& carried : actor->character.items)
                if (carried.location == item_location::kStored && carried.panel == item_panel::kInventory) inv.push_back(&carried);
            const auto [width, height] = d2d::rules::item_size(game_data->rules, held_item->code);
            if (const auto [column, row] = d2d::rules::free_spot(game_data->rules, inv, layout.cols, layout.rows, width, height, true);
                column >= 0
                && d2d::rules::put_in_grid(game_data->rules, actor->character.items, held_item, item_panel::kInventory, layout.cols, layout.rows, column, row)) {
                item_event(src.code, now_ms);                                          // FUN_005600a0's event 4
                return true;
            }
            return false;
        };
        // Phase 1 (0x562f70..0x563179): body slots 1..12, repeated while one moved.
        for (bool moved = true; moved;) {
            moved = false;
            for (int slot = body::kFirst; slot <= body::kLeftArmSwitch; ++slot) {
                const auto item_it = std::ranges::find_if(corpse.items, [&](const Item& item) {
                    return item.location == item_location::kEquipped && item.slot == slot;
                });
                if (item_it == corpse.items.end()) continue;
                const int base_slot = slot >= body::kRightArmSwitch ? slot - (body::kRightArmSwitch - body::kRightArm) : slot;
                const auto worn_by = wearer(*game_data, actor->character.header.cls, actor->character.items, actor->character.stats);
                // 0x562fa5 (FUN_0062eaf0): defer unwearable items to the next pass instead of dumping them into inventory.
                if (!d2d::rules::can_wear(game_data->rules, *item_it, base_slot, worn_by, required_level(*game_data, *item_it, worn_by.cls))) continue;
                // 0x562fed (FUN_0055f2d0): its slot, or the other side's when only its own is taken, paired with the other hand's.
                const auto other = d2d::rules::other_side(slot);
                const bool taken = worn_in(slot) != actor->character.items.end();
                const bool other_taken = other && worn_in(other) != actor->character.items.end();
                const int to_slot = d2d::rules::corpse_slot(slot, taken, other_taken);
                bool fits = to_slot > 0;
                if (fits && (base_slot == body::kRightArm || base_slot == body::kLeftArm))
                    if (const auto paired = worn_in(d2d::rules::other_side(to_slot)); paired != actor->character.items.end())
                        fits = d2d::rules::hands_ok(game_data->rules, *item_it, *paired, worn_by);
                if (fits) {
                    item_it->slot = to_slot;
                    const std::string code = item_it->code;
                    actor->character.items.push_back(std::move(*item_it));
                    if (to_slot <= body::kLast) d2d::rules::wield_enters(game_data->rules, actor->character.items, actor->character.items.back());   // 0x5630fa -> FUN_0063d1d0 (active gear only)
                    item_event(code, now_ms);                                                                                                       // 0x563130: FUN_00543d80
                    d2d::rules::replenish_arm(game_data->rules, actor->character.items.back());                                                     // 0x563139 / 0x563142
                    corpse.items.erase(item_it);
                    moved = true;
                    continue;
                }
                if (put_inventory(*item_it, true)) {
                    corpse.items.erase(item_it);
                    moved = true;
                }
            }
        }
        // Phase 2 (0x56319d..0x563335): remaining items (still-unwearable worn gear and
        // any cursor item) try auto-equip (FUN_00562e00) and belt (FUN_0062bad0 /
        // FUN_0063c790) while one moves, then the inventory grid (FUN_005600a0).
        for (int inv_phase = 0; inv_phase <= 1 && !corpse.items.empty();) {
            bool moved = false;
            for (auto item_it = corpse.items.begin(); item_it != corpse.items.end();) {
                const auto worn_by = wearer(*game_data, actor->character.header.cls, actor->character.items, actor->character.stats);
                if (const int slot = d2d::rules::auto_equip_slot(game_data->rules, actor->character.items, *item_it, worn_by,
                                                                 required_level(*game_data, *item_it, worn_by.cls));
                    slot > 0) {
                    item_it->location = item_location::kEquipped;
                    item_it->panel = 0;
                    item_it->slot = slot;
                    item_it->column = 0;
                    item_it->row = 0;
                    actor->character.items.push_back(std::move(*item_it));
                    d2d::rules::wield_enters(game_data->rules, actor->character.items, actor->character.items.back());   // FUN_00562e00 -> FUN_0063d1d0 (no FUN_00543d80 in Phase 2)
                    item_it = corpse.items.erase(item_it);
                    moved = true;
                    continue;
                }
                const int boxes = game_data->belts[std::size_t(belt_index(*game_data, actor->character.items))].boxes;
                if (const int box = d2d::rules::belt_box(game_data->rules, actor->character.items, *item_it, boxes); box >= 0) {
                    item_it->location = item_location::kBelt;
                    item_it->panel = 0;
                    item_it->slot = 0;
                    item_it->column = box;
                    item_it->row = 0;
                    actor->character.items.push_back(std::move(*item_it));
                    item_it = corpse.items.erase(item_it);
                    moved = true;
                    continue;
                }
                if (inv_phase != 0 && put_inventory(*item_it, false)) {
                    item_it = corpse.items.erase(item_it);
                    moved = true;
                    continue;
                }
                ++item_it;
            }
            if (!moved) ++inv_phase;
        }
        settle_requirements(*game_data, actor->character);   // FUN_00562f30 -> FUN_0055dbc0
        tome_add_new(had);   // each taken in: the bags (FUN_005600a0), the belt (FUN_0055c110 with 1, 0x5631bf), a body slot (FUN_0055c270)
        if (corpse.items.empty()) actor->corpses.erase(actor->corpses.begin() + std::ptrdiff_t(corpse_index));
        cues.cue("item_pickup", now_ms, actor->player.x, actor->player.y);
    }

// Reading a Scroll of Town Portal or a Tome's charge (C->S 0x20 on the
// item, FUN_0055e170 -> books.txt pSpell 2, FUN_005be290): the pair
// opens on this tick, no cast, whatever the player is doing; not dead,
// not in town, not with an item in hand. The skill bar's Town Portal
// (skill 220, srvdofunc 113) is the cast.

// The old pair goes first; the scroll's used up, or the tome's quantity
// goes down, only when the new one opened.
auto World::read_portal(std::vector<d2d::d2s::Item>::iterator scroll, std::uint32_t now_ms) -> void {
        // FUN_005be290 opens none in town nor in Uber Tristram (level 0x88),
        // FUN_0057eec0's mode gate none in state 0x36; held: FUN_0055e170's
        // FUN_0063c1e0.
        if (in_town(level) || (level && level->id == d2d::rules::level_ids::kUberTristram) || fight.dead() || fight.uninterruptable() || actor->held) return;
        const bool book = scroll->code == "tbk";
        if (book && scroll->quantity <= 0) return;
        close_portal_pair(std::size_t(actor->portal_pair));   // FUN_00535430, before the new one
        if (!open_portal_at(actor->player.x, actor->player.y, now_ms)) return;
        if (level->id == d2d::rules::RiteQuest::kSummit && rite.portal_opened()) rite_put_back(now_ms);   // FUN_0058cf00
        // FUN_0055e170 once the read answered (FUN_005bf240): a tome's charge goes (0x55e36b) and its
        // skill's count one down (FUN_0055e0d0); a scroll's count one down (0x55e3e9), then the scroll goes.
        // From the belt (FUN_00562390): it goes (FUN_00561e70), then its column drops (FUN_0055edc0).
        tome_apply(d2d::rules::tome_used(actor->tomes, d2d::rules::tome_skill(game_data->rules, *scroll)));
        const int belt_box = scroll->location == d2d::d2s::item_location::kBelt ? scroll->column : -1;
        if (book) --scroll->quantity;
        else {
            actor->character.items.erase(scroll);
            d2d::rules::belt_column_drop(actor->character.items, belt_box);
        }
        cues.cue_on(unit_key(kSoundOnPlayer, actor->id), "player_townportal_cast", now_ms, actor->player.x, actor->player.y);
    }

// Town Portal's action frame: a portal by the player and its twin at the
// town's portal spot (FUN_0056d130 → FUN_0056cf40, spawn index 11);
// the old pair goes. By the player: portal_spot from the caster; none,
// no portal (false).
auto World::open_portal(std::uint32_t now_ms) -> void { open_portal_at(actor->player.x, actor->player.y, now_ms); }

// A town portal pair `pair` closes (FUN_00535430 / FUN_00584870): an end
// on the Summit counts out of the Rite (RiteQuest::portal_closed); a
// player walking to either end stops taking it (take_portal -1).
auto World::close_portal_pair(std::size_t pair) -> void {
        for (const std::size_t end : { pair, pair + 1 })
            if (portal[end].level && portal[end].level->id == d2d::rules::RiteQuest::kSummit) rite.portal_closed();
        // Both ends are freed (FUN_00555600): a walk queued to either has lost its target (LAB_00481697).
        for (const auto& player : players)
            if (player->take_portal == int(pair) || player->take_portal == int(pair + 1)) player->take_portal = -1;
        portal[pair] = portal[pair + 1] = {};
    }

auto World::crowd_now() -> Crowd {
        Crowd crowd;
        for (const auto& player : players) {
            crowd.units.push_back(&player->player);
            if (player->merc) crowd.units.push_back(&player->merc->unit);
            if (player.get() != actor)                                  // the actor's pets come with fight.crowd
                for (const auto& pet : player->pets)
                    if (pet.monster.alive() && pet.where == level) crowd.units.push_back(&pet.monster.unit);
        }
        if (fight.mon_level == level) fight.crowd(crowd);
        return crowd;
    }

auto World::portal_spot(const Level& where, float x, float y) -> std::optional<std::pair<float, float>> {
        const int width = where.ds1.width() * 5, height = where.ds1.height() * 5;
        if (where.walk.empty()) return std::pair{ x, y };
        const Crowd crowd = &where == level ? crowd_now() : Crowd{};
        static constexpr UnitShape kProbe{ 0, 1, 0x3000 };
        const int from_x = int(std::floor(x * 5)), from_y = int(std::floor(y * 5));
        const auto spot = field_spot(game_data->field, from_x, from_y, from_x, from_y, 3, 0x3e01, 0xc01, [&](int at_x, int at_y) {
            if (at_x < 0 || at_y < 0 || at_x >= width || at_y >= height) return 0x27;
            int flags = where.walk[std::size_t(at_y) * std::size_t(width) + std::size_t(at_x)] | loot.items_at(&where, at_x, at_y);
            if (crowd.at((float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, kProbe, nullptr)) flags |= 0x1000;
            return flags;
        });
        if (!spot) return std::nullopt;
        return std::pair{ (float(spot->first) + 0.5f) / 5, (float(spot->second) + 0.5f) / 5 };
    }

auto World::open_portal_at(float portal_x, float portal_y, std::uint32_t now_ms, int pair, std::optional<std::pair<float, float>> town_spot) -> bool {
        const Level* act_town = game_data->town_of(level->id);
        if (in_town(level) || !act_town || act_town->portal_spot.first < 0) return false;
        const auto& town = *act_town;
        const auto by_caster = portal_spot(*level, portal_x, portal_y);
        if (!by_caster) { d2d::log::info("town portal: no room by ({:.1f}, {:.1f})", portal_x, portal_y); return false; }
        const auto [spot_x, spot_y] = *by_caster;
        const auto [town_x, town_y] = town.nearest_free(town_spot ? town_spot->first : town.portal_spot.first, town_spot ? town_spot->second : town.portal_spot.second);
        const std::size_t here = pair < 0 ? actor->portal_pair : std::size_t(pair);
        portal[here] = { level, spot_x, spot_y, now_ms };
        portal[here + 1] = { &town, town_x, town_y, now_ms };
        cues.cue("object_townportal", now_ms, spot_x, spot_y);
        d2d::log::info("town portal: {} ({:.1f}, {:.1f}) <-> {} ({:.1f}, {:.1f})", level_name(*level), spot_x, spot_y, level_name(town), town_x, town_y);
        return true;
    }

// A preset red portal made on the Frigid Highlands, the Arreat Plateau or the Frozen Tundra: its InitFn 12
// (FUN_0054fe70) names its hell and queues event 11 a frame on (FUN_00581410), which makes the twin there
// (FUN_0056cf40: twin_at) and links the two both ways (FUN_00621ce0). d2d opens them now as a game portal pair
// (kHellPortals, + 2 for each hell after Abaddon), this end on the object's own spot; the object is hidden, the
// pair draws it (hide_paired_red_portals: an arrival makes it before the level's states are in). Walking into
// either end takes the player out by the other (use_portal).
auto World::red_portal_made(std::size_t npc_index, std::uint32_t now_ms) -> bool {
    const int destination = d2d::rules::object_ids::red_portal_destination(level->id);
    // 0x553590: each end holds the other's spot.
    if (destination == 0 || npc_index >= level->npcs.size()) return false;
    const Level* hell = game_data->level(destination);
    if (!hell || hell->ds1.width() == 0) { d2d::log::info("not implemented: level {} (a red portal's far end)", destination); return false; }
    const std::size_t pair = red_portal_pair(destination);
    const auto& made = level->npcs[npc_index];
    const auto [twin_x, twin_y] = twin_at(*hell);
    portal[pair] = { level, made.x, made.y, now_ms };
    portal[pair + 1] = { hell, twin_x, twin_y, now_ms };
    d2d::log::info("red portal: {} ({:.1f}, {:.1f}) <-> {} ({:.1f}, {:.1f})", level_name(*level), made.x, made.y, level_name(*hell), twin_x, twin_y);
    return true;
}

// The level's preset red portals whose pair is open: hidden in its states, which must be the current ones (the
// tick after init_new_objects; swap_npc_states once the arrival's are in).
auto World::hide_paired_red_portals() -> void {
    const int destination = d2d::rules::object_ids::red_portal_destination(level->id);
    if (destination == 0 || portal[red_portal_pair(destination)].level != level) return;
    grow_states(npc_states, *level);
    for (std::size_t index = 0; index < level->npcs.size() && index < npc_states.size(); ++index)
        if (level->npcs[index].root == "objects" && level->npcs[index].object_id == d2d::rules::object_ids::kPermanentPortal) npc_states[index].hidden = true;
}

// Who may (0x58488f..0x58493d): while anyone is hostile with the actor (FUN_00535b10, FUN_00535af0) only their own town
// portal; none for 5 seconds after they declared hostility; another's town portal only in its owner's party, or in any
// once the owner has left the game. The last two say it's impossible (event 0x13), the first nothing.
// Another's town portal to a level with a quest (Levels.txt QuestFlag, QuestFlagEx in an expansion game) asks for that
// quest done (bit 0) by the one who enters (0x584990..0x584a48).
auto World::portal_lets_in(std::size_t end, std::uint32_t now_ms) -> bool {
        const std::size_t pair = end & ~std::size_t(1);
        const bool own = pair == actor->portal_pair, town_portal = portal_object(end) == 59;
        const Player& asker = *actor;
        bool hostilities = false, stranger = false;
        each_in_game([&](Player& other, int) {
            if (other.id == asker.id) return;
            if (asker.relations.get(asker.id, other.id, d2d::rules::kRelationHostile) != 0) hostilities = true;
            if (town_portal && other.portal_pair == pair && !same_party(asker, other)) stranger = true;
        });
        if (hostilities && !own) return false;
        const bool declared = asker.hostile_at && now_ms < *asker.hostile_at + 5000u;
        if (declared || (!own && stranger)) { fight.impossible(now_ms); return false; }
        const Level* leads_to = portal[end ^ 1].level;
        if (town_portal && !own && leads_to && std::size_t(leads_to->id) < game_data->level_quest.size())
            if (const int quest = game_data->level_quest[std::size_t(leads_to->id)][fight.game_expansion ? 1 : 0]; quest > 0 && !d2d::rules::quest::bit(quests(), quest, 0)) {
                fight.impossible(now_ms);
                return false;
            }
        return true;
    }

// Walking into one: out by the other (OperateFn 15, FUN_00584870).
auto World::use_portal(std::uint32_t now_ms) -> void {
        if (actor->take_portal < 0 || !portal[std::size_t(actor->take_portal)].level) return;
        const auto& taken = portal[std::size_t(actor->take_portal)];
        if (taken.level != level || std::hypot(taken.x - actor->player.x, taken.y - actor->player.y) > 2.f) {
            if (!actor->player.walking) actor->take_portal = -1;
            return;
        }
        if (host_warps) { actor->take_portal = -1; return; }   // joined: the host's portal moves us (it may refuse: a quest's level), its reassign brings us
        if (!portal_lets_in(std::size_t(actor->take_portal), now_ms)) { actor->take_portal = -1; return; }
        cues.cue_on(unit_key(kSoundOnPlayer, actor->id), "player_townportal_enter", now_ms, actor->player.x, actor->player.y);
        if (actor->take_portal == 2) {                       // to Tristram, by its own portal back (object 60)
            actor->take_portal = -1;
            const Level* tristram = game_data->level(d2d::rules::CainQuest::kTristram);
            if (!tristram || tristram->ds1.width() == 0) { d2d::log::info("not implemented: level 38 (the Cairn Stones' portal)"); return; }
            // Its twin (object 60, FUN_0056d130 -> FUN_0056cf40): at Tristram's type 11 spawn
            // tile (FUN_0061b060, + 3 subtiles; it has one, drlg.md "Spawn tiles and the start
            // spot"), twin_spot round it; the map's centre if d2d found none.
            if (portal[3].level != tristram) {
                float back_x = float(tristram->ds1.width()) / 2, back_y = float(tristram->ds1.height()) / 2;
                if (!tristram->starts.empty()) {
                    const int width = tristram->ds1.width() * 5, height = tristram->ds1.height() * 5;
                    const auto flags = [&](int sub_x, int sub_y) -> int {
                        if (sub_x < 0 || sub_y < 0 || sub_x >= width || sub_y >= height || tristram->walk.empty()) return 0x27;
                        return tristram->walk[std::size_t(sub_y) * std::size_t(width) + std::size_t(sub_x)];
                    };
                    const auto [spot_x, spot_y] = twin_spot(tristram->starts.front().first * 5 + 3, tristram->starts.front().second * 5 + 3, flags);
                    back_x = (float(spot_x) + 0.5f) / 5; back_y = (float(spot_y) + 0.5f) / 5;
                }
                portal[3] = { tristram, back_x, back_y, now_ms };
            }
            arrive(tristram, portal[3].x, portal[3].y + 0.6f, "the Cairn Stones' portal");
            return;
        }
        if (actor->take_portal == 6) {                       // down to Duriel (OperateFn 43: into level 73)
            // 0x584d00: object 100 to level 0x49's spawn tile.
            actor->take_portal = -1;
            const Level* lair = game_data->level(d2d::rules::SevenTombsQuest::kLair);
            if (!lair || lair->ds1.width() == 0) { d2d::log::info("not implemented: level 73 (Duriel's Lair)"); return; }
            const auto [to_x, to_y] = lair->portal_spot.first >= 0 ? lair->nearest_free(lair->portal_spot.first, lair->portal_spot.second)
                                                                  : lair->nearest_free(float(lair->ds1.width()) / 2, float(lair->ds1.height()) / 2);
            arrive(lair, to_x, to_y, "the way down to Duriel");
            return;
        }
        if (actor->take_portal >= 3 && std::size_t(actor->take_portal) < kGamePortals) {   // back to the Cairn Stones; the Canyon's, Act 5's pairs
            const auto& twin = portal[std::size_t(actor->take_portal ^ 1)];
            actor->take_portal = -1;
            if (!twin.level) { d2d::log::info("not implemented: the portal's far level isn't built"); return; }
            arrive(twin.level, twin.x, twin.y + 0.6f, "a quest portal");
            return;
        }
        const std::size_t arrival = std::size_t(actor->take_portal ^ 1);
        const auto other_end = portal[arrival];
        actor->take_portal = -1;
        // Back at the end its owner cast it from (player data +0x48,
        // FUN_005353f0): the pair closes (FUN_00584870). Anyone else's trip
        // keeps it.
        if (arrival == actor->portal_pair) close_portal_pair(arrival);
        actor->just_portaled_until = now_ms + 75 * kTickMs;         // 0x584c89: event 0xc ends it
        arrive(other_end.level, other_end.x, other_end.y + 0.6f, "a town portal");
    }

auto World::warp_clicked(const LevelWarp& warp, float x, float y) -> bool {
    const int unit_x = int(std::floor(warp.unit_x * 5)), unit_y = int(std::floor(warp.unit_y * 5));
    const float pixel_x = (x - y) * 80 - float((unit_x - unit_y) * 16), pixel_y = (x + y) * 40 - float((unit_x + unit_y) * 8);
    const auto [select_x, select_y, select_dx, select_dy] = warp.select;
    return pixel_x >= float(select_x) && pixel_x <= float(select_x + select_dx) && pixel_y >= float(select_y) && pixel_y <= float(select_y + select_dy);
}

auto World::warp_click_spot(const LevelWarp& warp) -> std::pair<float, float> {
    const int unit_x = int(std::floor(warp.unit_x * 5)), unit_y = int(std::floor(warp.unit_y * 5));
    const auto [select_x, select_y, select_dx, select_dy] = warp.select;
    const float diff = (float(select_x) + float(select_dx) / 2 + float((unit_x - unit_y) * 16)) / 80;
    const float sum = (float(select_y) + float(select_dy) / 2 + float((unit_x + unit_y) * 8)) / 40;
    return { (sum + diff) / 2, (sum - diff) / 2 };
}

auto World::warp_has_click_box(const LevelWarp& warp) -> bool { return warp.select[2] > 0 && warp.select[3] > 0; }

auto World::warp_close(const LevelWarp& warp, float x, float y) -> bool {
    const auto subtile = [](float cells) { return int(std::floor(cells * 5)); };
    return d2d::rules::unit_distance(subtile(x) - subtile(warp.unit_x), subtile(y) - subtile(warp.unit_y), 2, 0) < d2d::rules::kWarpReach;
}

auto World::warp_arrival(const Level& level, float unit_x, float unit_y) -> std::optional<std::pair<float, float>> {
    const auto spot = level.warp_spot(int(std::floor(unit_x * 5)), int(std::floor(unit_y * 5)));
    if (!spot) return std::nullopt;
    return std::pair{ (float(spot->first) + 0.5f) / 5, (float(spot->second) + 0.5f) / 5 };
}

}  // namespace d2d::game
