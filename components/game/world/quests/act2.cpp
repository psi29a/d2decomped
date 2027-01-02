// SPDX-License-Identifier: GPL-3.0-or-later
// Act 2's quests at the World's quest hooks (world.hpp: World::actN_*).
// A new act adds its own file like this one and a call at each hook.
#include "ai.hpp"
#include "fight.hpp"
#include "gamedata.hpp"
#include "level.hpp"
#include "log.hpp"
#include "world.hpp"
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <drlg.hpp>
#include <format>
#include <iterator>
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <monsters.hpp>
#include <object_ids.hpp>
#include <optional>
#include <outdoor_data.hpp>
#include <quest_music.hpp>
#include <quests.hpp>
#include <rules.hpp>
#include <shake.hpp>
#include <tuple>
#include <utility>
#include <vector>
#include <vendor.hpp>

namespace d2d::game {

namespace {

// Tyrael's portal is open: each player in the game's share of it, as FUN_0059cb20 walks them. Those in the Lair without bit
// 13, 3 or 4 (FUN_0059c860), then the party in Act 2 of each with bit 13 (0x59c9a0, 0x59c920: not with bit 0, 3 or 4) get
// bits 13 and 3 and Act 3 (FUN_0059c810); the rest without bit 0, 3 or 4 get bit 14 (0x59c9f0).
void tyrael_credit(World& world) {
        using Tombs = d2d::rules::SevenTombsQuest;
        const auto has = [&](int bit) { return d2d::rules::quest::bit(world.quests(), Tombs::kQuest, bit); };
        const auto credit = [&] {
            d2d::rules::quest::set(world.quests(), Tombs::kQuest, 13);
            d2d::rules::quest::set(world.quests(), Tombs::kQuest, 3);
            world.open_act(2);
        };
        world.each_in_game([&](World::Player& player, int) {
            if (world.level_of(player)->id == Tombs::kLair && !has(13) && !has(3) && !has(4)) credit();
        });
        std::vector<int> credited;
        world.each_in_game([&](World::Player& player, int) { if (player.party >= 0 && has(13)) credited.push_back(player.party); });
        world.each_in_game([&](World::Player& player, int their_act) {
            if (has(0) || has(3) || has(4)) return;
            if (their_act == 1 && std::ranges::contains(credited, player.party)) credit();
            else d2d::rules::quest::set(world.quests(), Tombs::kQuest, 14);
        });
    }

}  // namespace

auto World::act2_log(d2d::rules::QuestLogStates& log, const d2d::rules::QuestBits& bits) const -> void {
        log[d2d::rules::RadamentQuest::kQuest] = std::uint8_t(radament.log_state(bits));
        log[d2d::rules::TaintedSunQuest::kQuest] = std::uint8_t(tainted.log_state(bits));
        log[d2d::rules::HoradricStaffQuest::kQuest] = std::uint8_t(staff.log_state(bits, staff_items(), tainted.used));
        log[d2d::rules::ArcaneQuest::kQuest] = std::uint8_t(arcane.log_state(bits));
        log[d2d::rules::SummonerQuest::kQuest] = std::uint8_t(summoner.log_state(bits));
        log[d2d::rules::SevenTombsQuest::kQuest] = std::uint8_t(tombs.log_state(bits));
    }

// Act 2's records' +0xd4 for the first player, the chains after (FUN_00546270).
auto World::act2_join() -> void {
        opening2 = {};
        d2d::rules::ActTwoOpening::join(quests(), game_bits);
        radament = {};
        radament.join(quests(), game_bits, carries("ass"));
        tainted = {};
        tainted.join(quests(), game_bits);
        arcane = {};
        arcane.join(quests(), game_bits, carries("hst"));
        summoner = {};
        summoner.join(quests());
        tombs = {};
        { auto act = d2d::drlg::act_seed(game_data->map_seed); tombs.true_tomb = d2d::drlg::roll_act2_tombs(act).boss; }   // FUN_0061aeb0 -> FUN_00642230: act +0x94
        tombs.join(quests());
        staff = {};
        staff.join(quests(), staff_items(), !tombs.open || tombs.staff_placed);   // FUN_0059e850 asks record 0xe
        d2d::rules::act2_chain(d2d::rules::RadamentQuest::kQuest, radament, tombs, tainted, arcane);   // Act 2's root (FUN_00546270 at 0x546455)
    }

auto World::act2_enter(const Level& from, const Level& into) -> void {
        radament.enter(quests(), from.id, actor->id);
        if (from.id == d2d::rules::level_ids::kLutGholein) staff.rewarded.remove(actor->id);   // LAB_00599a00
        arcane.enter(quests(), from.id, into.id, actor->id);
        summoner.enter(from.id, into.id, actor->id);
        tombs.enter(quests(), from.id, into.id, actor->id);
        if (tainted.enter(from.id, into.id, actor->id))   // FUN_0059edc0: FUN_004bc500(quest seed, 15, 17)
            tainted.dark_in = d2d::rules::store_range(fight.spawning.quests, d2d::rules::TaintedSunQuest::kDarkLow, d2d::rules::TaintedSunQuest::kDarkHigh);
        if (into.id == d2d::rules::TaintedSunQuest::kTemple)   // the altar's InitFn 20 (FUN_0059a3f0): the level's rooms all come up
            for (const auto& object : into.npcs) if (object.root == "objects" && object.object_id == d2d::rules::TaintedSunQuest::kAltar) tainted.altar_seen();
    }

auto World::act2_talk(std::vector<d2d::rules::QuestMsg>& out, int hc_idx, bool fresh) -> void {
        std::ranges::copy(opening2.talk(quests(), hc_idx, actor->id, cain.missed), std::back_inserter(out));
        std::ranges::copy(radament.talk(quests(), hc_idx, actor->id), std::back_inserter(out));
        std::ranges::copy(tainted.talk(quests(), hc_idx, actor->id), std::back_inserter(out));
        std::ranges::copy(staff.talk(quests(), hc_idx, staff_items(), actor->id), std::back_inserter(out));
        std::ranges::copy(arcane.talk(quests(), hc_idx, [&] {          // the guard's line: one roll a talk on the quest seed
                              if (fresh) guard_line = 187 + int(fight.spawning.quests.next() % 3);
                              return std::uint32_t(guard_line - 187);
                          }, actor->id), std::back_inserter(out));
        std::ranges::copy(summoner.talk(quests(), hc_idx, actor->id), std::back_inserter(out));
        std::ranges::copy(tombs.talk(quests(), hc_idx, d2d::rules::quest::bit(game_bits, d2d::rules::ArcaneQuest::kQuest, 13), actor->id), std::back_inserter(out));
    }

auto World::act2_talk_closed(int hc_idx) -> void {
        radament.talk_closed(quests(), hc_idx);
        arcane.talk_closed(quests(), hc_idx);
        if (tombs.talk_closed(quests(), hc_idx)) each_in_game([&](Player&, int) { tombs.mark(quests()); });
    }

auto World::act2_said(int hc_idx, int message_string) -> void {
        opening2.said(quests(), game_bits, hc_idx, message_string, actor->id);
        const int radament_was = radament.state;
        radament.said(quests(), game_bits, hc_idx, message_string, actor->id);
        if (radament_was != 5 && radament.state == 5) d2d::rules::act2_chain(d2d::rules::RadamentQuest::kQuest, radament, tombs, tainted, arcane);
        const int tainted_was = tainted.state;
        tainted.said(quests(), game_bits, hc_idx, message_string, actor->id);
        if (tainted_was == 1 && tainted.state == 2) each_in_game([&](Player&, int) { tainted.mark(quests()); });   // Drognan's 348 (0x59ed05)
        // Its own end (0x59ed15) or Jerhyn's 430 (0x59cc72..0x59cccf) runs the Tainted Sun's +0xf0.
        if ((tainted_was != 5 && tainted.state == 5) || (hc_idx == d2d::rules::SevenTombsQuest::kJerhyn && message_string == d2d::rules::SevenTombsQuest::kStart))
            d2d::rules::act2_chain(d2d::rules::TaintedSunQuest::kQuest, radament, tombs, tainted, arcane);
        arcane.said(quests(), game_bits, hc_idx, message_string, room_of(*level, actor->player.x, actor->player.y), actor->id);
        summoner.said(quests(), game_bits, message_string, actor->id);
        if (const auto heard = tombs.said(quests(), game_bits, hc_idx, message_string, level->id == d2d::rules::SevenTombsQuest::kLair, actor->id); heard.town_portal) {
            // Tyrael's (FUN_0056d130: object 59 to level 40), searched from the
            // free spot by the player (the caller's own spot isn't traced).
            const auto [from_x, from_y] = level->nearest_free(actor->player.x, actor->player.y + 0.6f);
            // Its town end asks for spawn type 12, which no tile has (FUN_0059dfd0): the town's first spawn tile, type 10's
            // (0x545830, tools/emu/tyrael_portal_spot.py).
            const Level* lut = game_data->town_of(level->id);
            open_portal_at(from_x, from_y, now, -1, lut && lut->spawn_at[10].first >= 0 ? std::optional(lut->spawn_at[10]) : std::nullopt);
            if (heard.act3) open_act(2);                                  // Act 3 open
            tyrael_credit(*this);
            d2d::log::info("The Seven Tombs: Tyrael's portal");
        } else if (heard.take_staff) {
            for (const char* code : { "hst", "vip", "msf" }) take_carried(code);
        }
        if (staff.said(quests(), hc_idx, message_string, actor->id)) take_carried("tr1");   // the scroll read: it goes
    }

auto World::act2_quest_step() -> void {
        radament.tick();
        if (tainted.tick(quests())) each_in_game([&](Player&, int) { tainted.mark(quests()); });
        if (tombs.tick()) durielportal_open(day_at);
        if (summoner.tick())                                // each player with bit 13 in the Sanctuary: voice 0x33
            each_in_game([&](Player& player, int) {
                if (d2d::rules::quest::bit(quests(), d2d::rules::SummonerQuest::kQuest, 13) && level_of(player)->id == d2d::rules::SummonerQuest::kSanctuary)
                    class_cue("act2_complete_summoner", day_at);
            });
    }

// Tyrael's think (NpcStationary, FUN_005e73a0), each frame of the Lair's
// turn: once his portal is open (FUN_0059df50: record +0xf) and no player is
// within 12 of him (FUN_006416d0, the sweep at 0x59df30), or at once in a game
// joined done (+0x3d returns before the sweep), and not in a talk
// (FUN_005e7350: FUN_00572dc0 0, then mode 0), he leaves (FUN_005ddfc0 mode
// 0: npc_collapse, DT then DD), for good; every player (FUN_0059c750 -> FUN_005537d0) with the quest's
// bit 13 gets unit event 0x36, act2_complete_tombs (LAB_0059c710).
auto World::tyrael_frame() -> void {
        // InitFn 21 (0x59db50) runs when the orifice's room comes up,
        // which can be long after entering the true tomb on a saved game.
        if (level->id == tombs.true_tomb && tombs.later && tombs.staff_placed && !tombs.timer_started) {
            const auto orifice = std::ranges::find(level->npcs, d2d::rules::operate_fn::kOrifice, &Npc::operate_fn);
            if (orifice != level->npcs.end() && tombs.orifice_seen())
                operated.try_emplace({ level, int(orifice - level->npcs.begin()) }, now);
        }
        if (level->id != d2d::rules::SevenTombsQuest::kLair) return;
        // InitFn 38 (FUN_0059dad0): a door first seen after the kill is
        // already ON. An existing door finishes OP on its event-1 frame.
        if (tombs.duriel_dead || !tombs.open) {
            for (std::size_t i = 0; i < level->npcs.size(); ++i) {
                const auto& door = level->npcs[i];
                if (door.object_id != d2d::rules::object_ids::kTyraelDoor) continue;
                const auto state = doors.find({ level, int(i) });
                if (state == doors.end()) set_door_mode(int(i), 2, now);
                else if (state->second.mode == 1) {
                    const auto due = state->second.when + std::uint32_t(door.op_frames) * kTickMs;
                    if (now >= due) set_door_mode(int(i), 2, due);
                }
                break;
            }
        }
        if (!(tombs.tyrael_portal || tombs.tyrael_done) || tombs.tyrael_gone) return;
        for (std::size_t i = 0; i < level->npcs.size() && i < npc_states.size(); ++i) {
            const auto& npc = level->npcs[i];
            if (npc.hc_idx != d2d::rules::SevenTombsQuest::kTyrael) continue;
            // Every player on the Lair: this turn's, and one ticked in an earlier turn that came here since (elsewhere).
            // The sweep's FUN_006416d0(player, Tyrael) < 12 (0x59df41): their path subtiles, each axis less half of
            // each one's size (FUN_00620510: a player 2, Tyrael his MonStats2 SizeX), rules::unit_range
            // (tools/emu/tyrael_holds.py).
            constexpr int kHold = 12, kPlayerSize = 2;
            const int at_x = npc_states[i].x.subtile(), at_y = npc_states[i].y.subtile();
            const auto holds = [&](const Player& player) {
                if (level_of(player) != level) return false;
                return player.talking[0] == int(i)
                    || (!tombs.tyrael_done
                        && d2d::rules::unit_range(player.player.x.subtile() - at_x, player.player.y.subtile() - at_y, kPlayerSize, npc.size_x) < kHold);
            };
            const bool held = std::ranges::any_of(players, [&](const auto& player) { return holds(*player); })
                           || std::ranges::any_of(elsewhere, [&](const Player* player) { return holds(*player); });
            if (held) continue;
            npc_collapse(*game_data, npc, npc_states[i], day_at);
            tombs.tyrael_gone = true;
            each_in_game([&](Player&, int) { if (d2d::rules::quest::bit(quests(), d2d::rules::SevenTombsQuest::kQuest, 13)) class_cue("act2_complete_tombs", day_at); });
            d2d::log::info("The Seven Tombs: Tyrael leaves");
        }
    }

auto World::act2_tick() -> void {
        // The act's sky (S->C 0x53, FUN_0059a100 / FUN_0059a170): dark
        // while the Tainted Sun has it out and the player's in Act 2; a
        // joined game's comes from the host.
        // One clock, not one an act: d2d's players share a level (local
        // co-op), a joined game's sky is the host's.
        if (const bool dark = tainted.dark && act() == 1; !hosted_quests && dark != day.eclipse) day.set(dark ? 5 : 2, 0, dark);
    }

auto World::act2_alert(int hc_idx) -> bool {
        return d2d::rules::ActTwoOpening::alert(quests(), hc_idx)
            || radament.alert(quests(), hc_idx)
            || tainted.alert(quests(), hc_idx)
            || d2d::rules::HoradricStaffQuest::alert(quests(), hc_idx, staff_items())
            || arcane.alert(quests(), hc_idx)
            || d2d::rules::SummonerQuest::alert(quests(), hc_idx)
            || tombs.alert(quests(), hc_idx);
    }

auto World::act2_kill(const Fight::Kill& kill, std::uint32_t now_ms) -> void {
        if (kill.type == d2d::rules::monster_ids::kRadament) radament_died(kill, now_ms);
        if (kill.type == d2d::rules::SevenTombsQuest::kDuriel) {     // FUN_0059d050: each player in the Lair (FUN_0059cfb0)
            // The client's quake (durieldeathcontrol, do 36), whatever the quest: the death hook's (0x4ad368).
            each_player([](Player& player) { player.events.push_back(ev::QuestQuake{ d2d::rules::QuestQuake::duriel }); });
            // The killer's bit 5, the record open, wherever they are; then each player in the Lair (FUN_0059cfb0). Each who
            // gets it brings their party in Act 2 (LAB_0059cf20).
            std::vector<int> credited;
            const auto due = [&](bool by_him) {
                const auto had = d2d::rules::quest::bit(quests(), d2d::rules::SevenTombsQuest::kQuest, 5);
                tombs.duriel_died(quests(), by_him);
                if (!had && d2d::rules::quest::bit(quests(), d2d::rules::SevenTombsQuest::kQuest, 5) && actor->party >= 0) credited.push_back(actor->party);
            };
            if (tombs.open) each_in_game([&](Player& player, int) { if (player.id == kill.killer) due(true); });
            each_player([&](Player&) { due(level->id == d2d::rules::SevenTombsQuest::kLair); });
            each_in_game([&](Player& player, int their_act) {
                if (their_act == 1 && std::ranges::contains(credited, player.party)) tombs.duriel_died(quests(), true);
            });
            // FUN_0059d050 at 0x59d15c: the registered prison door starts opening now.
            if (level->id == d2d::rules::SevenTombsQuest::kLair) {
                const auto door = std::ranges::find(level->npcs, d2d::rules::object_ids::kTyraelDoor, &Npc::object_id);
                if (door != level->npcs.end()) set_door_mode(int(door - level->npcs.begin()), 1, now_ms);
            }
            d2d::log::info("The Seven Tombs: Duriel is dead");
        }
        // The Summoner (FUN_0059c150): each player by him (his room or one next to it) takes part
        // (FUN_0059be70), then each with bit 13, near him or not, brings their party in Act 2 (LAB_0059c0a0,
        // LAB_0059c020), the rest heard of it (LAB_0059c0f0).
        if (kill.type == d2d::rules::monster_ids::kSummoner && summoner.open) {
            const auto by_kill = [&](const Player& player) { return level->id == d2d::rules::SummonerQuest::kSanctuary && near_room(kill.x, kill.y, player.player.x, player.player.y); };
            each_player([&](Player& player) { if (by_kill(player)) summoner.killed(quests(), true); });
            party_bits_all(d2d::rules::SummonerQuest::kQuest, { 13, 1 });
            each_in_game([&](Player&, int) { summoner.killed(quests(), false); });
            d2d::log::info("The Summoner: dead");
        }
    }

// The Summoner's first think opens his record; then a log moved with flag 1 (FUN_00544300) is sent
// (S->C 0x5d) to each player its record's callback passes (rules::quest_log_goes_to: FUN_005988b0,
// FUN_00599f50, FUN_0059ad50, FUN_0059bcb0, FUN_0059c650), for act 2's records but a2q2's.
auto World::act2_update() -> void {
        // Radament's GreaterMummy think past A1/A2 (FUN_005f2b10 at 0x5f2c47 -> FUN_00599420):
        // in Sewers Level 3, raises state to 3, sends log 2 (flag 1 once) and marks every player.
        for (auto& monster : fight.monsters)
            if (monster.type == d2d::rules::monster_ids::kRadament && std::exchange(monster.greeted, false)
                && !hosted_quests && radament.engaged(level->id)) {
                each_in_game([&](Player&, int) { radament.mark(quests()); });
                d2d::log::info("Radament's Lair: Radament thinks, the log at {}", radament.log);
            }
        // His first think (FUN_005f85c0: AI control +0x14 0 -> 1) opens it (FUN_0059c330).
        if (!summoner.started && !hosted_quests && level->id == d2d::rules::SummonerQuest::kSanctuary)
            for (const auto& monster : fight.monsters)
                if (monster.type == d2d::rules::monster_ids::kSummoner && monster.alive() && monster.ai_state != 0) {
                    summoner.engaged(quests());
                    each_in_game([&](Player&, int) { summoner.mark(quests()); });   // every player's bit 2 (FUN_0059c330's mark)
                    break;
                }
        const std::tuple<int, bool*, const int*> records[] = { { d2d::rules::RadamentQuest::kQuest, &radament.news, &radament.log }, { d2d::rules::TaintedSunQuest::kQuest, &tainted.news, &tainted.log },
                                                  { d2d::rules::ArcaneQuest::kQuest, &arcane.news, &arcane.log }, { d2d::rules::SummonerQuest::kQuest, &summoner.news, &summoner.log },
                                                  { d2d::rules::SevenTombsQuest::kQuest, &tombs.news, &tombs.log } };
        for (const auto& [quest, news, log] : records) {
            if (!std::exchange(*news, false)) continue;
            for (auto& player : players) {
                const auto difficulty = std::size_t(std::clamp(player->character.header.active_difficulty(), 0, 2));
                if (d2d::rules::quest_log_goes_to(player->character.header.quests[difficulty], quest)) player->events.push_back(ev::QuestNews{ quest, *log });
            }
        }
    }

// FUN_0059a7e0 walks every player in the game (FUN_005537d0). With the
// record open: the share to all on the altar's level (FUN_0059a680 compares
// levels, not rooms; a closed one, bit 15, has none from it), then to the
// Act 2 party of each with bit 13 (LAB_0059a0b0, 0x59a040), then the line
// (LAB_0059a730) to everyone with bit 13 and bit 14 to whoever is neither
// done nor due (LAB_00599fe0). Open or not, a Viper Amulet is counted for
// each other player who wants one (LAB_0059a770).
auto World::sun_altar_walks(std::uint32_t now_ms, bool& took_part) -> int {
        using Sun = d2d::rules::TaintedSunQuest;
        const int operator_id = actor->id;
        int amulets = 0;
        each_in_game([&](Player& player, int) {
            if (player.id != operator_id) amulets += Sun::wants_amulet(quests(), carries("vip"), carries("hst")) ? 1 : 0;
        });
        if (!tainted.open) return amulets;
        each_player([&](Player&) { static_cast<void>(Sun::credit(quests())); });   // the line: below
        party_bits_all(Sun::kQuest, { 1, 13 });
        each_in_game([&](Player&, int) {
            if (d2d::rules::quest::bit(quests(), Sun::kQuest, 13)) {
                class_cue("act2_complete_tainted", d2d::rules::quest_line_due(0x34, now_ms));
                took_part = true;
            }
            Sun::missed(quests());
        });
        return amulets;
    }

}  // namespace d2d::game
