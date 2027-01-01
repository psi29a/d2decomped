// SPDX-License-Identifier: GPL-3.0-or-later
// Act 4's quests at the World's quest hooks (world.hpp: World::actN_*;
// rules/quests_act4.hpp, docs/research/re/quests-act4.md).
#include "ai.hpp"
#include "ai/units.hpp"
#include "fight.hpp"
#include "gamedata.hpp"
#include "level.hpp"
#include "log.hpp"
#include "npc.hpp"
#include "world.hpp"
#include <algorithm>
#include <array>
#include <d2s_items.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <object_ids.hpp>
#include <quest_clock.hpp>
#include <quest_music.hpp>
#include <quests.hpp>
#include <quests_act4.hpp>
#include <rules.hpp>
#include <shake.hpp>
#include <uniques.hpp>

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <format>
#include <functional>
#include <iterator>
#include <optional>
#include <tuple>
#include <utility>
#include <vector>

namespace d2d::game {

namespace {
// A seal's boss and where it comes, by its OperateFn (FUN_005b6b70 / 6bc0 /
// 6c10: the seal's spot plus these subtiles; [0x744304]+0xb28..).
struct SealBoss { int operate_fn, superunique, off_x, off_y; };
constexpr std::array<SealBoss, 3> kSealBosses{ { { d2d::rules::operate_fn::kSealInfector, 0x24, -12, -52 },
                                                 { d2d::rules::operate_fn::kSealDeSeis, 0x25, -39, 33 },   // 0x5b6bc0
                                                 { d2d::rules::operate_fn::kSealVizier, 0x26, 32, 16 } } };   // 0x5b6c10
constexpr std::uint32_t kFlashFrames = 27;   // object 131's InitFn 59: event 7 at +0x1b frames
}  // namespace

// A seal's superunique and its minions at subtile (x, y) on the sanctuary
// (FUN_00545c30 -> FUN_0054e600).
auto World::seal_boss(const Level& where, int superunique, int x, int y) -> bool {
        if (std::size_t(superunique) >= game_data->superuniques.size()) return false;
        const int diff = actor->character.header.active_difficulty();
        const auto& row = game_data->superuniques[std::size_t(superunique)];
        const auto stands = spawn_near(where, row.type, x, y, { -1, 5 }, row.autopos);   // FUN_005a09e0: at the spot (AutoPos: a random one of its room), else at radius 5 (rings 3 to 15 off)
        if (!stands) { d2d::log::info("{}: nowhere to stand", row.name); return false; }
        const auto [at_x, at_y] = *stands;
        auto boss = make_monster(*game_data, row.type, at_x, at_y, fight.rng, diff, false, fight.game_players(), where.id, d2d::rules::Rng{ fight.spawning.game.next() }, fight.spawning.region(where.id));
        // An ancient's gear (rules::ancient_gear), made in FUN_005b2a00 before FUN_005a49b0's superunique
        // setup: at its start level.
        std::vector<d2d::rules::SpawnGear> gear;
        const auto& type_info = game_data->monsters.types[std::size_t(row.type)];
        for (auto& [code, loc] : d2d::rules::ancient_gear(game_data->rules, row.type, diff)) {
            const std::uint32_t unit_seed = fight.spawning.game.next(), item_seed = fight.spawning.game.next();
            gear.push_back({ std::move(code), loc, 4, d2d::rules::start_level(type_info, diff, area_monster_level(*game_data, where.id, diff)), unit_seed, item_seed });
        }
        const auto worn = spawn_gear(*game_data, gear, diff);
        // On its own seed past its life (as the room fill and the Gidbinn's guardian draw them): `difficulty`
        // more unique mods (FUN_005a0600), its minions' count MinGrp + rand(MaxGrp - MinGrp + 1), each + difficulty
        // when both are set (FUN_005a0c00, a draw even when they're equal), then its name seed (FUN_005a0ce0).
        d2d::rules::Rng own = boss.seed;
        own.next();
        const auto mods = d2d::rules::superunique_mods(game_data->umods, type_info, row.mods, diff, own);
        const int more = row.min_grp && row.max_grp ? diff : 0;
        const int count = own(row.max_grp - row.min_grp + 1) + row.min_grp + more;
        own.next();
        make_boss(*game_data, boss, d2d::rules::Boss::superunique, mods, superunique, 0, diff, boss.seed, fight.game_players(), gear.empty() ? nullptr : &worn);
        finish_unit_seed(*game_data, boss);   // its life on its unit seed, then the rest of the stat init's draws
        boss.aware = true;
        const int minion = game_data->monsters.types[std::size_t(row.type)].minion[0] >= 0 ? game_data->monsters.types[std::size_t(row.type)].minion[0] : row.type;
        const int lead_x = boss.unit.x.subtile(), lead_y = boss.unit.y.subtile();
        const int leader = fight.add_monster(std::move(boss), &where);
        for (int i = 0; i < count; ++i) {
            const auto spot = spawn_near(where, minion, lead_x, lead_y, { 3 });   // FUN_005b23c0 at radius 3 (rings to 9 off): none where nowhere fits
            if (!spot) continue;
            const auto [minion_x, minion_y] = *spot;
            auto follower = make_monster(*game_data, minion, minion_x, minion_y, fight.rng, diff, false, fight.game_players(), where.id, d2d::rules::Rng{ fight.spawning.game.next() }, fight.spawning.region(where.id));
            make_boss(*game_data, follower, d2d::rules::Boss::minion, mods, -1, 0, diff, follower.seed, fight.game_players());   // its mods' inits (FUN_0058f380)
            finish_unit_seed(*game_data, follower);
            follower.aware = true;
            follower.leader = leader;                                 // its leader the seal's boss (FUN_0058f380: the group it joins)
            fight.add_monster(std::move(follower), &where);
        }
        d2d::log::info("{} comes (superunique {})", row.name, superunique);
        return true;
    }

auto World::act4_log(d2d::rules::QuestLogStates& log, const d2d::rules::QuestBits& bits) const -> void {
        log[d2d::rules::IzualQuest::kQuest] = std::uint8_t(izual.log_state(bits));
        log[d2d::rules::HellforgeQuest::kQuest] = std::uint8_t(hellforge.log_state(bits));
        log[d2d::rules::TerrorQuest::kQuest] = std::uint8_t(terror.log_state(bits));
    }

auto World::act4_join() -> void {
        izual = {};
        izual.join(quests());
        hellforge = {};
        if (!actor->character.fresh) hellforge.join(quests(), carries(d2d::rules::HellforgeQuest::kStone));   // fresh: no +0xd4
        terror = {};
        terror.join(quests(), actor->character.header.expansion());
        diablo_dead_at = gems_at = 0;
        izual_ghost_in = 0;
        izual_ghost_due = false;
        izual_level = nullptr;
        gem_rounds = 0;
        forge_inited = false;
        seal_bosses.clear();
        fortress_warp_done = end_movie = game_closed = last_portal_made = false;
        act4_chain();
    }

// Each record's +0xf0 (a4q1 LAB_005b38e0 -> a4q3 LAB_005b5f40 -> a4q2
// LAB_005b4530): a quest done or shut opens the next.
auto World::act4_chain() -> void {
        if (izual.open && izual.state != 5) return;
        hellforge.opened();
        if (hellforge.open && hellforge.state != 5) return;
        terror.opened();
    }

auto World::act4_enter(const Level& /*from*/, const Level& into) -> void {
        izual.enter(quests(), into.id);
        hellforge.enter(quests(), into.id);
        terror.enter(quests(), into.id);
    }

auto World::act4_talk_closed(int hc_idx) -> void {
        izual.talk_closed(hc_idx);
        hellforge.talk_closed(hc_idx);
        terror.talk_closed(hc_idx);
    }

auto World::act4_talk(std::vector<d2d::rules::QuestMsg>& out, int hc_idx) -> void {
        std::ranges::copy(d2d::rules::Act4Opening::talk(quests(), hc_idx), std::back_inserter(out));
        std::ranges::copy(izual.talk(quests(), hc_idx, actor->id), std::back_inserter(out));
        std::ranges::copy(hellforge.talk(quests(), hc_idx, carries(d2d::rules::HellforgeQuest::kStone), actor->id), std::back_inserter(out));
        std::ranges::copy(terror.talk(quests(), hc_idx, actor->character.header.expansion()), std::back_inserter(out));
        std::ranges::copy(d2d::rules::Hadriel::talk(quests(), hc_idx, terror.dead), std::back_inserter(out));
    }

auto World::act4_said(int hc_idx, int message_string) -> void {
        d2d::rules::Act4Opening::said(quests(), hc_idx, message_string);
        // The Fallen Angel's reward (FUN_005b39a0): 2 skill points (FUN_006272b0 stat 5).
        if (const auto heard = izual.said(quests(), hc_idx, message_string, actor->id); heard.skill_points || heard.chain) {
            actor->character.stats.values[d2d::d2s::kSkillPts] += heard.skill_points;
            if (heard.skill_points) d2d::log::info("The Fallen Angel: Tyrael's reward, +{} skill points", heard.skill_points);
            if (heard.chain) act4_chain();
        }
        // The Hellforge (FUN_005b6100): Cain's soulstone (FUN_005466b0 "mss "), his reward.
        if (const auto heard = hellforge.said(quests(), hc_idx, message_string, actor->id); heard.gives_stone || heard.chain) {
            if (heard.gives_stone) { give_item(d2d::rules::HellforgeQuest::kStone, now); d2d::log::info("The Hellforge: Cain's soulstone"); }
            if (heard.chain) act4_chain();
        }
        // Tyrael's 670 and 681 give every player in the game the state's bit (FUN_005537d0 with LAB_005b3860 /
        // LAB_005b4560), not only the one who spoke.
        if (hc_idx == d2d::rules::IzualQuest::kTyrael && message_string == d2d::rules::IzualQuest::kTold)
            each_in_game([&](Player&, int) { izual.mark(quests()); });
        // Terror's End (FUN_005b4670): LoD, Tyrael's portal 5 cells east of him (FUN_005b45e0).
        const bool opens_portal = terror.said(quests(), hc_idx, message_string, actor->character.header.expansion()).portal;
        if (hc_idx == d2d::rules::TerrorQuest::kTyrael && message_string == d2d::rules::TerrorQuest::kTold)
            each_in_game([&](Player&, int) { terror.mark(quests()); });
        if (opens_portal && game_data->builder) {
            const auto tyrael = std::ranges::find(level->npcs, d2d::rules::TerrorQuest::kTyrael, &Npc::hc_idx);
            if (tyrael != level->npcs.end()) {
                make_quest_object(*level, d2d::rules::object_ids::kLastPortal, int(tyrael->x * 5) + 5, int(tyrael->y * 5));
                d2d::log::info("Terror's End: Tyrael opens the way to Harrogath");
            }
        }
    }

auto World::act4_alert(int hc_idx) -> bool {
        return d2d::rules::Act4Opening::alert(quests(), hc_idx) || izual.alert(quests(), hc_idx) || hellforge.alert(quests(), hc_idx)
            || terror.alert(quests(), hc_idx, actor->character.header.expansion()) || d2d::rules::Hadriel::alert(quests(), hc_idx);
    }

auto World::act4_kill(const Fight::Kill& kill, std::uint32_t now_ms) -> void {
        if (hosted_quests) return;
        if (kill.type == d2d::rules::IzualQuest::kIzual) {                // FUN_005b4020, his ghost 3 ticks on
            namespace quest = d2d::rules::quest;
            constexpr int kIzualQuest = d2d::rules::IzualQuest::kQuest;
            quest::state_to(izual.state, 4);
            // A record shut at the first join (+9 clear) credits no one and keeps no spot.
            if (izual.open) {
                izual.ghost_due = true; izual.spot_x = kill.x; izual.spot_y = kill.y;
                const auto owed = [&] { return !quest::bit(quests(), kIzualQuest, 0) && !quest::bit(quests(), kIzualQuest, 1); };
                const auto credit = [&] { quest::set(quests(), kIzualQuest, 13); quest::set(quests(), kIzualQuest, 1); };
                // The killer, wherever they are (bits 2..11 cleared).
                each_in_game([&](Player& player, int) { if (kill.killer != 0 && player.id == kill.killer) izual.killed(quests(), kill.x, kill.y); });
                // Every player in his room or one next to it (FUN_005b3f20), their steps kept.
                each_player([&](Player& player) { if (owed() && near_room(kill.x, kill.y, player.player.x, player.player.y)) credit(); });
                // Then the party of each with bit 13, its members in Act 4 (LAB_005b3de0 -> LAB_005b3d70).
                std::vector<int> credited;
                each_in_game([&](Player& player, int) { if (player.party >= 0 && quest::bit(quests(), kIzualQuest, 13)) credited.push_back(player.party); });
                each_in_game([&](Player& player, int their_act) {
                    if (their_act != 3 || !owed() || !std::ranges::contains(credited, player.party)) return;
                    credit();
                    d2d::rules::act4_detail::clear_steps(quests(), kIzualQuest);
                });
                each_in_game([&](Player&, int) { if (owed()) quest::set(quests(), kIzualQuest, 14); });   // LAB_005b3cd0
            }
            // His death (mode 0) runs his questcomplete mod's client hook (0x4ad2f0,
            // class 0x100): the jingle for each client seeing him.
            music_cue_near("music_quest_izual", kill.x, kill.y);
            izual_ghost_in = d2d::rules::quest_timer_steps(3);
            izual_level = level;                       // the kill's turn is its level's (kill.level is the monster's level, not an area)
            d2d::log::info("The Fallen Angel: Izual is dead");
        }
        if (kill.type == d2d::rules::HellforgeQuest::kHephasto) {         // FUN_005b65d0: the Hellforge Hammer
            loot.put({ .code = d2d::rules::HellforgeQuest::kHammer }, kill.x, kill.y, kill.level, fight.spawning.game, now_ms);
            d2d::log::info("The Hellforge: Hephasto drops the hammer");
        }
        if (std::ranges::contains(d2d::rules::TerrorQuest::kSealBosses, kill.super) && terror.boss_died()) diablo_release(now_ms);
        if (kill.type == d2d::rules::TerrorQuest::kDiablo && !terror.dead) {   // FUN_005b52e0 -> FUN_005b4d20
            const bool expansion = actor->character.header.expansion();
            // Every player in his room or one next to it (FUN_005b5140), not
            // done, takes part (FUN_005b4d20), then the party of each with bit 13,
            // its members in Act 4 (FUN_005b4da0); the rest bit 14 (LAB_005b4970).
            // Classic: the next difficulty opens (FUN_00538680); with bit 13 the
            // client plays the end on leaving (S->C 0x5d -> FUN_004a2cb0: DAT_007a0604);
            // the 90 / 95 s timer runs (act4_update). LoD goes on to Tyrael's portal.
            namespace quest = d2d::rules::quest;
            constexpr int kTerrorQuest = d2d::rules::TerrorQuest::kQuest;
            const auto done = [&] { return quest::bit(quests(), kTerrorQuest, 0); };
            const auto takes_part = [&](const Player& player) {
                const bool was_done = done(), their_expansion = player.character.header.expansion();
                terror.diablo_died(quests(), their_expansion, player.id);
                if (!was_done && !their_expansion) open_act(4);
            };
            // A record shut at the first join (+9 clear) runs none of the players' callbacks.
            if (terror.open) {
                // FUN_005b5140 also leaves out a player with bit 1; the party share and bit 14 look at bit 0 alone.
                each_player([&](Player& player) {
                    if (!quest::bit(quests(), kTerrorQuest, 1) && near_room(kill.x, kill.y, player.player.x, player.player.y)) takes_part(player);
                });
                std::vector<int> credited;
                each_in_game([&](Player& player, int) { if (player.party >= 0 && quest::bit(quests(), kTerrorQuest, 13)) credited.push_back(player.party); });
                each_in_game([&](Player& player, int their_act) {
                    if (their_act == 3 && std::ranges::contains(credited, player.party) && !done()) takes_part(player);
                });
                each_in_game([&](Player&, int) { if (!done()) quest::set(quests(), kTerrorQuest, 14); });
                // FUN_005b49c0: each player with bit 13 gets unit event 0x4b, the client's
                // quest music (act4_kill_diablo, music_quest_diablo; rules::QuestMusic).
                each_player([&](Player&) {
                    if (!quest::bit(quests(), kTerrorQuest, 13)) return;
                    class_cue("act4_kill_diablo", d2d::rules::quest_line_due(0x4b, now_ms));
                    music_cue("music_quest_diablo");
                });
            }
            if (!terror.dead) { terror.dead = true; if (terror.open) { terror.log = 13; terror.news = true; } }   // no one by him, or shut: the record's death all the same
            if (!expansion) {
                diablo_dead_at = std::max(now_ms, 1u);
                end_movie = d2d::rules::quest::bit(quests(), kTerrorQuest, 13);
            }
            d2d::log::info("Terror's End: Diablo is dead{}", expansion ? "" : " (classic: the next difficulty is open)");
        }
    }

// FUN_005b5230 (once): every monster in the Chaos Sanctuary but Diablo, not
// dead and not a pet, dies (mode 0, FUN_005a7e60 / FUN_005a7c20); Diablo
// comes 10 ticks on (FUN_005b4be0 -> FUN_005b4b60).
auto World::diablo_release(std::uint32_t now_ms) -> void {
        if (terror.released) return;
        terror.released = true;
        fight.spawning.seals_broken = true;
        // FUN_005b5230 broadcasts the quest flag; FUN_0046b290 starts
        // diablo appears only for clients in the Chaos Sanctuary.
        if (level->id == d2d::rules::level_ids::kChaosSanctuary)
            each_player([](Player& player) { player.events.push_back(ev::QuestQuake{ d2d::rules::QuestQuake::diablo }); });
        if (level->id == d2d::rules::level_ids::kChaosSanctuary)
            for (std::size_t i = 0; i < fight.monsters.size(); ++i)
                if (auto& monster = fight.monsters[i]; monster.alive() && monster.type != d2d::rules::TerrorQuest::kDiablo) {
                    monster.hit_points = 0;
                    set_mode(*game_data, monster, "DT", now_ms);
                    fight.killed(i, now_ms, false);
                }
        terror.arm();
        d2d::log::info("Terror's End: the seals are broken, Diablo comes");
    }

// A quest-clock step: a4q1's timer (3 ticks, 0x5b3e60) and a4q2's
// release (1 tick, again till Diablo comes: FUN_005b4be0) run.
auto World::act4_quest_step() -> void {
        if (izual_ghost_in > 0 && --izual_ghost_in == 0) izual_ghost_due = true;
        if (terror.release_step()) terror.diablo_due = true;
    }

auto World::act4_update(std::uint32_t now_ms) -> void {
        if (hosted_quests) return;
        // Izual's first think (FUN_005b4390): the Fallen Angel's log sent again.
        for (auto& monster : fight.monsters)
            if (monster.type == d2d::rules::IzualQuest::kIzual && std::exchange(monster.greeted, false)) {
                izual.greet();
                d2d::log::info("The Fallen Angel: Izual's first think, the log at {}", izual.log);
            }
        // a4q1's timer (FUN_005b3e60): the log 3, then Izual's ghost (0x196)
        // where he fell, an NPC.
        if (std::exchange(izual_ghost_due, false)) {
            izual.ghost_timer();
            if (std::exchange(izual.ghost_due, false))
                if (const auto& ghost = game_data->mon_npc[std::size_t(d2d::rules::IzualQuest::kGhost)]; !ghost.code.empty()) {
                    const Level& died = izual_level ? *izual_level : *level;
                    auto npc = ghost;
                    std::tie(npc.x, npc.y) = died.nearest_free(izual.spot_x, izual.spot_y);
                    const_cast<Level&>(died).npcs.push_back(std::move(npc));   // GameData owns its levels mutable (gamedata.cpp)
                    d2d::log::info("The Fallen Angel: Izual's ghost");
                }
        }
        // His ghost leaves (NpcStationary, FUN_005e73a0 class 0x196) once a player has heard it (675: data +0x12) and none
        // is within 5 of it (FUN_005b43f0, FUN_005b43d0) or in a talk with it: into death for good, and unit event 0x4a to
        // each player with bit 13 (FUN_005b4440).
        if (izual.ghost_told && !hosted_quests)
            for (std::size_t i = 0; i < level->npcs.size() && i < npc_states.size(); ++i) {
                const auto& ghost = level->npcs[i];
                auto& state = npc_states[i];
                if (ghost.hc_idx != d2d::rules::IzualQuest::kGhost || state.mode == "DT" || state.mode == "DD") continue;
                const auto holds = [&](const Player& player) {
                    return level_of(player) == level
                        && (player.talking[0] == int(i) || d2d::rules::unit_distance(int(std::floor(ghost.x * 5)) - player.player.x.subtile(), int(std::floor(ghost.y * 5)) - player.player.y.subtile(), ghost.size_x, 2) < 5);
                };
                if (std::ranges::any_of(players, [&](const auto& player) { return holds(*player); })
                    || std::ranges::any_of(elsewhere, [&](const Player* player) { return holds(*player); })) continue;
                npc_collapse(*game_data, ghost, state, now_ms);
                each_in_game([&](Player&, int) { if (d2d::rules::quest::bit(quests(), d2d::rules::IzualQuest::kQuest, 13)) class_cue("act4_free_izual", now_ms); });
                d2d::log::info("The Fallen Angel: Izual's ghost is gone");
            }
        // A log moved with flag 1 (FUN_00544300): sent again (S->C 0x5d) to
        // each player its record's callback passes (FUN_005b3940, FUN_005b4e40, FUN_005b59c0).
        for (auto [news, quest, log] : { std::tuple{ &izual.news, d2d::rules::IzualQuest::kQuest, &izual.log }, std::tuple{ &hellforge.news, d2d::rules::HellforgeQuest::kQuest, &hellforge.log },
                                    std::tuple{ &terror.news, d2d::rules::TerrorQuest::kQuest, &terror.log } })
            if (std::exchange(*news, false))
                for (auto& player : players) {
                    const auto difficulty = std::size_t(std::clamp(player->character.header.active_difficulty(), 0, 2));
                    if (d2d::rules::quest_log_goes_to(player->character.header.quests[difficulty], quest)) player->events.push_back(ev::QuestNews{ quest, *log });
                }
        // The seals' bosses at their flash's event 7 (FUN_005b5750 -> FUN_00545c30); one with nowhere to stand, 10 frames on again.
        const Level* sanctuary = game_data->level(d2d::rules::level_ids::kChaosSanctuary);
        for (auto due = seal_bosses.begin(); due != seal_bosses.end();)
            if (now_ms < due->at || !sanctuary) ++due;
            else if (seal_boss(*sanctuary, due->superunique, due->x, due->y)) due = seal_bosses.erase(due);
            else { due->at = now_ms + kBossAgainFrames * kTickMs; ++due; }
        // The forge's gems (event 7, FUN_005b6710): a round each 20 frames,
        // round 4 a perfect, 3 and 2 flawless, 1 plain, rand(7) on the quest
        // seed (FUN_005438b0; skulls the seventh); LoD, a rune rand(11) on by
        // difficulty after the last. They fall at the forge wherever the
        // player is (the River of Flame's floor kept till they're back).
        const Level* river = game_data->level(d2d::rules::level_ids::kRiverOfFlame);
        const Npc* forge = nullptr;
        if (river)
            if (const auto found = std::ranges::find(river->npcs, d2d::rules::operate_fn::kHellforge, &Npc::operate_fn); found != river->npcs.end()) forge = &*found;
        // The forge's InitFn (48, FUN_005b5a20) as its room comes up, once:
        // d2d's rooms stay up (player_moved). game.exe's come up again after
        // one's freed and rerun it, which only re-sets the mode and puts the
        // log back to 2 if Cain's talk had set 1 / 4 (quests-act4.md).
        if (!forge_inited && forge)
            if (const auto made = fight.spawning.levels.find(river); made != fight.spawning.levels.end())
                if (const int room = room_of(*river, forge->x, forge->y); room >= 0 && std::ranges::contains(made->second.order, std::size_t(room))) {
                    forge_inited = true;
                    hellforge.forge_seen();
                }
        if (gems_at && now_ms >= gems_at && forge) {
            const int diff = std::clamp(actor->character.header.active_difficulty(), 0, 2);
            const auto& area_levels = game_data->area_level;
            const int alvl = std::size_t(river->id) < area_levels.size() ? area_levels[std::size_t(river->id)][std::size_t(diff)] : 1;
            const auto& table = d2d::rules::HellforgeQuest::kGems[std::size_t(gem_rounds == 4 ? 2 : gem_rounds == 1 ? 0 : 1)];
            for (int share = 0; share < std::max(gem_shares, 1); ++share) {   // +0x14: one each player it credited
                const char* gem = table[std::size_t(fight.spawning.quests(7))];
                loot.put({ .code = gem }, forge->x, forge->y, alvl, fight.spawning.game, now_ms, false, 0, river);
                d2d::log::info("The Hellforge: round {}, {}", gem_rounds, gem);
            }
            if (--gem_rounds > 0) gems_at = now_ms + d2d::rules::HellforgeQuest::kRoundFrames * kTickMs;
            else {
                gems_at = 0;
                if (actor->character.header.expansion()) {
                    const int rune = d2d::rules::HellforgeQuest::kRuneFirst[std::size_t(diff)] + fight.spawning.quests(11);
                    loot.put({ .code = std::format("r{:02}", rune) }, forge->x, forge->y, alvl, fight.spawning.game, now_ms, false, 0, river);
                    d2d::log::info("The Hellforge: the rune r{:02}", rune);
                }
            }
        }
        // a4q2's timer (FUN_005b4be0), its 10th run on: Diablo at his start
        // point (object 255) in the sanctuary, wherever the player is. Not
        // there (+8 not found): it waits for its next run.
        if (std::exchange(terror.diablo_due, false) && sanctuary && !terror.diablo_made) {
            const auto start = std::ranges::find(sanctuary->npcs, d2d::rules::object_ids::kDiabloStart, &Npc::object_id);
            // FUN_005b4b60: at the point, else at radius 5, else 10 (rings to 15, 30), off the units there.
            const auto spot = start == sanctuary->npcs.end() ? std::nullopt
                            : spawn_near(*sanctuary, d2d::rules::TerrorQuest::kDiablo, int(std::floor(start->x * 5)), int(std::floor(start->y * 5)), { -1, 5, 10 });
            if (spot) {
                const int diff = actor->character.header.active_difficulty();
                const auto [at_x, at_y] = *spot;
                auto diablo = make_monster(*game_data, d2d::rules::TerrorQuest::kDiablo, at_x, at_y, fight.rng, diff, true, fight.game_players(), sanctuary->id, d2d::rules::Rng{ fight.spawning.game.next() }, fight.spawning.region(sanctuary->id));
                if (const auto boss = d2d::rules::act_boss(diablo.type, game_data->monsters.types[std::size_t(diablo.type)].base)) {   // FUN_005b1cf0
                    diablo.boss = d2d::rules::Boss::unique;
                    diablo.mods = boss->mods;
                    diablo.half_freeze = boss->half_freeze;
                }
                diablo.aware = true;
                fight.add_monster(std::move(diablo), sanctuary);
                terror.diablo_came();
                d2d::log::info("Terror's End: Diablo");
            }
        }
        // a4q2's timer after Diablo, classic (FUN_005b4be0, wall-clock ms): 90 s
        // each player (FUN_005b4a80): with bit 13 to the fortress (FUN_0053aec0
        // level 103), without it the client leaves (S->C 0x50 -> C->S 0x69);
        // 95 s the game closes (FUN_00530590).
        // The 75 s step (FUN_0052e2a0) saves each client's character to the
        // realm (game +0x6a 1 / 2, FUN_00532400); any other game does
        // nothing (0x52e2aa), nor does d2d.
        if (diablo_dead_at && now_ms - diablo_dead_at >= 90000 && !fortress_warp_done) {
            fortress_warp_done = true;
            const Level* fortress = game_data->level(d2d::rules::level_ids::kPandemoniumFortress);
            if (d2d::rules::quest::bit(quests(), d2d::rules::TerrorQuest::kQuest, 13) && fortress && fortress->start.first >= 0)
                arrive(fortress, fortress->start.first, fortress->start.second, "the end of Terror's End");
            else game_closed = true;
        }
        if (diablo_dead_at && now_ms - diablo_dead_at >= 95000) {
            diablo_dead_at = 0;
            game_closed = true;
            d2d::log::info("Terror's End: the game closes");
        }
    }

// The last blow's share (FUN_005b5c10 walks the striker's party with
// FUN_005b5b00, wherever in the act): a member neither done nor due loses
// their hammer and soulstone, gets bits 13 and 1 and loses 2..11, and adds a
// gem a round (data +0x14, the striker's 1). Then every player neither done
// nor due gets bit 14 (LAB_005b5bb0).
auto World::forge_share() -> void {
        using Forge = d2d::rules::HellforgeQuest;
        namespace quest = d2d::rules::quest;
        const auto due_or_done = [&] { return quest::bit(quests(), Forge::kQuest, 0) || quest::bit(quests(), Forge::kQuest, 1); };
        const Player& striker = *actor;
        const int in_act = act();
        gem_shares = 1;
        each_in_game([&](Player& player, int their_act) {
            if (&player == &striker || !same_party(player, striker) || their_act != in_act || due_or_done()) return;
            while (carries(Forge::kHammer)) take_carried(Forge::kHammer);
            while (carries(Forge::kStone)) take_carried(Forge::kStone);
            quest::set(quests(), Forge::kQuest, 13);
            quest::set(quests(), Forge::kQuest, 1);
            for (int bit = 2; bit < 12; ++bit) quest::set(quests(), Forge::kQuest, bit, false);
            ++gem_shares;
        });
        each_in_game([&](Player&, int) { if (!due_or_done()) quest::set(quests(), Forge::kQuest, 14); });
    }

// Act 4's quest objects (World::operate): true when it was one.
auto World::act4_operate(int npc_index, std::uint32_t now_ms) -> bool {
        using namespace d2d::rules::operate_fn;
        const auto& object = level->npcs[std::size_t(npc_index)];
        // The Hellforge (OperateFn 49, FUN_005b5c10): the soulstone set in,
        // then three blows of the hammer in hand; its event 7 at mode 3's
        // FrameCnt3 starts the gems (act4_update).
        if (object.operate_fn == kHellforge) {
            if (hosted_quests) return true;
            const bool in_hand = std::ranges::any_of(actor->character.items, [](const d2d::d2s::Item& item) {
                return item.code == d2d::rules::HellforgeQuest::kHammer && item.location == d2d::d2s::item_location::kEquipped
                    && (item.slot == d2d::d2s::body_location::kRightArm || item.slot == d2d::d2s::body_location::kLeftArm); });
            const auto struck = hellforge.operate(quests(), carries(d2d::rules::HellforgeQuest::kStone), in_hand);
            if (struck.takes_stone) { take_carried(d2d::rules::HellforgeQuest::kStone); doors[{ level, npc_index }] = Door{ 2, now_ms }; d2d::log::info("The Hellforge: the soulstone set"); }
            if (struck.done) {
                take_carried(d2d::rules::HellforgeQuest::kHammer);
                forge_share();
                doors[{ level, npc_index }] = Door{ 3, now_ms };
                gem_rounds = d2d::rules::HellforgeQuest::kRounds;
                gems_at = now_ms + d2d::rules::HellforgeQuest::kStrikeFrames * kTickMs;
                cues.cue("quest_hellforge_smash", now_ms, object.x, object.y);
                // S->C 0x89 event 14 (0x5b5dfc) to the game; its client entry (0x46b300)
                // plays the jingle with the forge (object 376) near its player.
                music_cue_near("music_quest_forge", object.x, object.y);
                fight.start_show("hfcontrol", object.x, object.y, now_ms);
                d2d::log::info("The Hellforge: the soulstone is shattered");
            }
            return true;
        }
        // The seals (52, 54..56): open once (mode 1). 54..56 (FUN_005b6b70 /
        // 6bc0 / 6c10) keep the seal's spot plus their offset and put the
        // flash (object 131, FUN_005b6ad0) at a free spot near it
        // (FUN_00545340: size 3, mask 0x3f11, 100 rings; its unit bits meet who
        // stands there, loot.units_at); only with the flash
        // made does the seal open (FUN_005b5630). The flash's event 7, 27
        // frames on (InitFn 59), makes the boss there (act4_update). All five
        // open and the three dead release Diablo.
        if (object.operate_fn == kSeal || object.operate_fn == kSealInfector || object.operate_fn == kSealDeSeis || object.operate_fn == kSealVizier) {
            if (hosted_quests || operated.contains({ level, npc_index })) return true;
            Crowd seal_crowd;
            for (const auto& one : players) {
                seal_crowd.units.push_back(&one->player);
                if (one->merc) seal_crowd.units.push_back(&one->merc->unit);
            }
            for (std::size_t npc_at = 0; npc_at < npc_states.size() && npc_at < level->npcs.size(); ++npc_at)
                if (level->npcs[npc_at].root != "objects" && !npc_states[npc_at].hidden) seal_crowd.units.push_back(&npc_states[npc_at]);
            if (fight.mon_level == level)
                for (const auto& monster : fight.monsters)
                    if (monster.targetable()) seal_crowd.units.push_back(&monster.unit);
            const auto* was_standing = std::exchange(loot.standing, &seal_crowd);
            const std::function<int(int, int)> seal_units = [&](int at_x, int at_y) { return loot.units_at(at_x, at_y); };
            const auto flash_spot = [&](int at_x, int at_y) { return level->free_area(at_x, at_y, 3, 0x3f11, 100, seal_units); };
            for (const auto& [operate_fn, superunique, off_x, off_y] : kSealBosses)
                if (object.operate_fn == operate_fn) {
                    const auto spot = flash_spot(int(std::floor(object.x * 5)) + off_x, int(std::floor(object.y * 5)) + off_y);
                    if (!spot) { loot.standing = was_standing; return true; }
                    const std::uint32_t event7 = now_ms + kFlashFrames * kTickMs;
                    if (!game_data->afterglow.code.empty())
                        fires.push_back({ level, &game_data->afterglow, (float(spot->first) + 0.5f) / 5, (float(spot->second) + 0.5f) / 5, now_ms, event7 });
                    seal_bosses.push_back({ superunique, spot->first, spot->second, event7 });
                }
            loot.standing = was_standing;
            operated[{ level, npc_index }] = now_ms;
            if (terror.seal(object.object_id)) diablo_release(now_ms);
            return true;
        }
        // Tyrael's portal (OperateFn 73, FUN_005b5880): LoD, Terror's End done or
        // in this game: word 0x1c bits 0 and 13, then to Harrogath (FUN_0054b830(0x6d, 5):
        // its start; FUN_005b4ff0: level 0x6d's waypoint, this difficulty's).
        // The first time, the player not busy (FUN_00535060): +0x4c set and S->C 0x61 {5}
        // to their client (ACT04END, then in LoD D2X_INTRO). A LAN joiner's goes to their
        // machine (ClientSession::lan_publish).
        if (object.operate_fn == kLastPortal) {
            if (!actor->character.header.expansion() || (!d2d::rules::quest::bit(quests(), d2d::rules::TerrorQuest::kQuest, 0) && !d2d::rules::quest::bit(quests(), d2d::rules::TerrorQuest::kQuest, 13))) return true;
            if (!d2d::rules::quest::bit(quests(), 0x1c, 0)) { d2d::rules::quest::set(quests(), 0x1c, 0); d2d::rules::quest::set(quests(), 0x1c, 13); if (!player_busy(*actor)) { actor->cutscene = true; actor->movie = 5; } }
            const Level* harrogath = game_data->level(d2d::rules::level_ids::kHarrogath);
            if (!harrogath || harrogath->start.first < 0) { d2d::log::warn("Harrogath didn't build; Tyrael's portal stays shut"); return true; }
            set_waypoint(waypoint_index(*game_data, d2d::rules::level_ids::kHarrogath));
            arrive(harrogath, harrogath->start.first, harrogath->start.second, "Tyrael's portal");
            return true;
        }
        return false;
    }

}  // namespace d2d::game
