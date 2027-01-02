// SPDX-License-Identifier: GPL-3.0-or-later
// The World (world.hpp): the quest hooks every act uses: talks, bosses' deaths, Cain, the
// Cube. The rest is in this directory.
#include "world.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "character.hpp"
#include "cues.hpp"
#include "fight.hpp"
#include "gamedata.hpp"
#include "level.hpp"
#include "log.hpp"
#include "spawning.hpp"
#include "world/quest_records.hpp"

#include <act1/andariel.hpp>
#include <act1/burial_grounds.hpp>
#include <act1/cain.hpp>
#include <act1/den.hpp>
#include <act1/tools.hpp>
#include <act1/tower.hpp>
#include <act2/arcane.hpp>
#include <act2/horadric_staff.hpp>
#include <act2/opening.hpp>
#include <act2/radament.hpp>
#include <act2/seven_tombs.hpp>
#include <act2/summoner.hpp>
#include <act2/tainted_sun.hpp>
#include <act3/blackened_temple.hpp>
#include <act3/golden_bird.hpp>
#include <act3/guardian.hpp>
#include <act3/khalim.hpp>
#include <act3/lam_esen.hpp>
#include <act4/hellforge.hpp>
#include <act4/izual.hpp>
#include <act4/terror.hpp>
#include <act5/betrayal.hpp>
#include <act5/eve.hpp>
#include <act5/prison.hpp>
#include <act5/rescue.hpp>
#include <ambient_dip.hpp>
#include <cube.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <drops.hpp>
#include <hire.hpp>
#include <level_builder.hpp>  // IWYU pragma: keep (GameData::builder's type)
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <monsters.hpp>
#include <object_ids.hpp>
#include <quest.hpp>
#include <quest_clock.hpp>
#include <quest_log.hpp>
#include <quest_music.hpp>
#include <rules.hpp>
#include <shrines.hpp>
#include <sound_ids.hpp>
#include <town_intros.hpp>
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
#include <optional>
#include <ranges>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::game {

// FUN_00463740: whether subtile (x, y) lies in the room holding subtile
// (from_x, from_y) or in one of that room's near list (FUN_00619790), the
// next-door levels' close rooms and a warp's room included, those come up
// (missile_rooms).
static bool room_near_holds(const GameData& game_data, const Spawning& spawning, const Level& level, int from_x, int from_y, int x, int y) {
    const auto rects = missile_rooms(game_data, level, (float(from_x) + 0.5f) / 5, (float(from_y) + 0.5f) / 5, &spawning);
    const int act_x = level.world_x * 5 + x, act_y = level.world_y * 5 + y;
    return std::ranges::any_of(rects | std::views::drop(1), [&](const auto& rect) {
        return act_x >= rect[0] && act_y >= rect[1] && act_x < rect[0] + rect[2] && act_y < rect[1] + rect[3];
    });
}

// FUN_00555230 for an object: its unit seed {a game seed step, 666} (FUN_00552df0), then its init
// (FUN_0054f5d0: add_object) on the game's object seed (game +0x10f0, Spawning::objects).
auto World::make_quest_object(const Level& into, int oid, int spot_x, int spot_y) -> void {
        if (!game_data->builder) return;
        auto& level_into = const_cast<Level&>(into);               // GameData owns its levels mutable (gamedata.cpp)
        const auto before = level_into.npcs.size();
        const auto unit_seed = fight.spawning.game.next();
        add_object(*game_data, game_data->builder->objects, game_data->builder->obj_row, level_into, oid, spot_x, spot_y, fight.spawning.objects);
        if (level_into.npcs.size() > before) level_into.npcs.back().seed = d2d::rules::Rng{ unit_seed };
    }

auto World::town_intros() -> std::uint64_t& {
        return actor->character.header.intros[std::size_t(std::clamp(actor->character.header.active_difficulty(), 0, 2))];
    }

auto World::quest_talk(int hc_idx, bool fresh) -> std::vector<d2d::rules::QuestMsg> {
        if (hosted_quests) return {};
        std::vector<d2d::rules::QuestMsg> out;
        act1_talk(out, hc_idx, fresh);
        act2_talk(out, hc_idx, fresh);
        act3_talk(out, hc_idx);
        act4_talk(out, hc_idx);
        act5_talk(out, hc_idx);
        std::ranges::copy(d2d::rules::TownIntros::talk(quests(), town_intros(), hc_idx, actor->character.header.cls), std::back_inserter(out));
        return out;
    }

// Tools of the Trade: whether the player has the Horadric Malus
// (FUN_00558110 'hdm '); the malus stand operated (OperateFn 21).
auto World::holding_malus() const -> bool {
        return carries("hdm");
    }

// Tools of the Trade's log (FUN_00591d30 -> FUN_00591cd0): the player's own
// malus (FUN_00558110 'hdm '), else with a party (FUN_00554630 not 0xffff)
// any member's, wherever they are (FUN_00540510 -> LAB_00591ca0: record 3
// data +0xa0, cleared first at 0x591d0a).
auto World::malus_party() const -> bool {
        if (holding_malus()) return true;
        if (actor->party < 0) return false;
        const auto holds = [&](const Player& player) { return same_party(player, *actor) && carries(player, "hdm"); };
        return std::ranges::any_of(players, [&](const auto& player) { return holds(*player); }) || std::ranges::any_of(elsewhere, [&](const Player* player) { return holds(*player); });
    }

// The malus stand (OperateFn 21, FUN_00591ac0): at clvl 8 the malus drops
// from it (FUN_00559a30) and it's used (mode 2); too low, "I can't"
// (FUN_00553380, voice 0x13: impossible_1). With the quest off it starts in
// mode 2 (InitFn 15, FUN_00544950: World::act1_enter).
auto World::malus_stand(int npc_index, std::uint32_t now_ms) -> void {
        const auto& object = level->npcs[std::size_t(npc_index)];
        const bool unmoved = tools.state != 4;
        const auto stand = tools.operate(quests(), int(actor->character.stats.get(d2d::d2s::kLevel)));
        if (stand == d2d::rules::ToolsQuest::Stand::refuse) class_cue("impossible_1", now_ms);
        if (stand == d2d::rules::ToolsQuest::Stand::drop || !tools.active) operated.try_emplace({ level, npc_index }, now_ms);
        if (stand != d2d::rules::ToolsQuest::Stand::drop) return;
        if (unmoved) each_in_game([&](Player&, int) { tools.mark(quests()); });   // FUN_00591ac0: only as the state goes to 4 (0x591340)
        const auto& area_levels = game_data->area_level;
        const int alvl = std::size_t(level->id) < area_levels.size() ? area_levels[std::size_t(level->id)][std::size_t(std::clamp(actor->character.header.active_difficulty(), 0, 2))] : 1;
        loot.put({ .code = "hdm" }, object.x, object.y, alvl, fight.spawning.game, now_ms);
        d2d::log::info("Tools of the Trade: the Horadric Malus");
    }

// A player leaves (FUN_00543bd0 -> FUN_005438e0(1, 0)): every record's
// +0xc8 hook runs, open or not, whatever its act. Each drops the leaver's
// unit id from the record's lists (FUN_00545240), so a rejoin under a new
// id doesn't fill a 32-id list with ids no longer in the game. "If done":
// FUN_00545530 (quest::left_rewarded). The hooks, set by each init in the
// table at 0x731510:
//   Den LAB_005901f0 (+0x1c, data list), Burial LAB_00590c10 (+0x1c),
//   Cain LAB_00592cf0 (+0x1c if done, data +0xb4, +0x138), Tower
//   LAB_00594bb0 (data +0x8c, +0x34, +0), Andariel LAB_005961c0 (+0x1c if
//   done, data +0, +0x84, +0x108; set only at her death, 0x5967d1);
//   Act 2's opening LAB_005987b0 (data +0); Radament LAB_00598980, the
//   Staff LAB_00599a10, Arcane LAB_0059ad40, Summoner LAB_0059bf70, Tombs
//   LAB_0059c6b0 (+0x1c if done), Tainted Sun LAB_00599fb0 (that and data
//   +0x14); Lam Esen LAB_005b7610, Golden Bird LAB_005ba990, Temple
//   LAB_005bb400, Guardian LAB_005bc710 (+0x1c if done); Izual
//   LAB_005b3e30, Hellforge LAB_005b6050 (+0x1c); Prison of Ice
//   LAB_00589d20 (+0x1c, data +0, and data +0xd8 down one if they carry
//   the potion, FUN_00558110 'ice '). Khalim's (LAB_005b7fe0) is a bare
//   ret; the table's other inits (Blade FUN_005b9850, Terror's End
//   FUN_005b54c0, the other openings ...) write no +0xc8. Rescue LAB_00587f20
//   (+0x1c, data +0): its +0x1c the players paid (RescueQuest::paid).
// The other lists the hooks take the leaver from change nothing d2d could
// keep, so it keeps none of them: Tools' data +0x14 (LAB_00591a60) and
// Tainted Sun's data +0x14 are added to (FUN_00591490, FUN_005997f0) and
// never searched; Siege's +0x1c (LAB_005870d0) is added to (FUN_00586e70)
// and no a5q1 function reads it; Tower's data +0x8c is added to only by
// FUN_00594dd0, which never adds (quests-act1.md); Prison's, Betrayal's
// (LAB_0058b460), Rite's (LAB_0058c750) and Eve's (LAB_0058dcf0) +0x1c and
// data +0 have no FUN_00545200 in Act 5 but Siege's and Rescue's
// (game-calls.tsv), so Prison's and Betrayal's FUN_005452c0 find no one.
// FUN_005b9e70 sends each other player the log worked out for them. The
// last item leaving sets the record's log to 6, which a LAN observer sees as 7.
static void send_golden_bird_recovery(World& world, int actor_id) {
    using Bird = d2d::rules::GoldenBirdQuest;
    for (auto& player : world.players) {
        if (player->id == actor_id) continue;
        const auto difficulty = std::size_t(std::clamp(player->character.header.active_difficulty(), 0, 2));
        const auto& bits = player->character.header.quests[difficulty];
        if (!d2d::rules::quest_log_goes_to(bits, Bird::kQuest)) continue;
        const int state = world.golden_bird.log_state(bits, world.carries(*player, Bird::kFigurine),
                                                     world.carries(*player, Bird::kBird), false);
        player->events.push_back(ev::QuestNews{ Bird::kQuest, state });
    }
}

auto World::quests_left(int id) -> void {
        namespace quest = d2d::rules::quest;
        const auto& bits = quests();
        const auto if_done = [&](quest::Players& rewarded, int word) { quest::left_rewarded(rewarded, bits, word, id); };
        den.left(id);
        burial.rewarded.remove(id);
        if_done(cain.rewarded, d2d::rules::CainQuest::kQuest);
        cain.missed.remove(id);
        cain.thanked.remove(id);
        tower.due.remove(id);
        tower.told.remove(id);
        if (andy.leave_hook) {
            if_done(andy.rewarded, d2d::rules::AndyQuest::kQuest);
            andy.cain.remove(id);
            andy.akara.remove(id);
            andy.kashya.remove(id);
        }
        opening2.told.remove(id);
        if_done(radament.rewarded, d2d::rules::RadamentQuest::kQuest);
        if_done(staff.rewarded, d2d::rules::HoradricStaffQuest::kQuest);
        if_done(tainted.rewarded, d2d::rules::TaintedSunQuest::kQuest);
        if_done(arcane.rewarded, d2d::rules::ArcaneQuest::kQuest);
        if_done(summoner.rewarded, d2d::rules::SummonerQuest::kQuest);
        if_done(tombs.rewarded, d2d::rules::SevenTombsQuest::kQuest);
        rescue.paid.remove(id);
        if_done(lam_esen.rewarded, d2d::rules::LamEsenQuest::kQuest);
        using Bird = d2d::rules::GoldenBirdQuest;
        if_done(golden_bird.rewarded, Bird::kQuest);
        if (!hosted_quests && golden_bird.carrier_left(carries(Bird::kFigurine), carries(Bird::kBird))) send_golden_bird_recovery(*this, id);
        if_done(temple.rewarded, d2d::rules::BlackenedTempleQuest::kQuest);
        if_done(guardian.rewarded, d2d::rules::GuardianQuest::kQuest);
        izual.rewarded.remove(id);
        hellforge.rewarded.remove(id);
        if (carries(d2d::rules::PrisonQuest::kPotionCode)) --prison.potions;   // add [edi+0xd8], -1 (0x589d6d)
    }

// Andariel's death hook (FUN_005965a0): the quest's bits; the player's
// kill for it opens Act 2 (the save's progression, FUN_00538680) and
// drops two chipped gems and a standard one (0x7361dc / 0x736444, each
// a step of the game's quest rng % 7, FUN_005438b0).
auto World::andariel_died(const Fight::Kill& kill, std::uint32_t now_ms) -> void {
        namespace quest = d2d::rules::quest;
        constexpr int kQuest = d2d::rules::AndyQuest::kQuest;
        andy.leave_hook = true;   // rec+0xc8 = LAB_005961c0 (0x5967d1), whoever killed her
        if (!andy.active) { quest::state_to(andy.state, 4); andy.after_kill = 1; return; }   // shut (+9): no one's credited
        const bool first = kill.killer != 0 && andy.killed(quests());   // the killer's (FUN_00596210); a monster's kill none
        if (kill.killer == 0) { quest::state_to(andy.state, 4); andy.after_kill = 1; }
        if (first) {
            open_act(1);
            for (const auto* codes : { d2d::rules::AndyQuest::kChipped, d2d::rules::AndyQuest::kChipped, d2d::rules::AndyQuest::kStandard })
                loot.put({ codes[fight.spawning.quests.next() % 7] }, kill.x, kill.y, kill.level, fight.spawning.game, now_ms);
        }
        // Every player (FUN_005965a0's passes): those in her lair neither done nor
        // closed get the news lists and the killer's share (FUN_00596260 ->
        // FUN_00596210); then each with bit 13 brings their party in Act 1,
        // neither done nor due, the same (0x596440 -> FUN_00596320);
        // anyone else neither done nor due bit 14 (0x5963e0); each with bits 1
        // and 13 their act1_complete_andariel (0x596170, unit event 0x21).
        each_player([&](Player& player) {
            auto& bits = quests();
            if (level->id != d2d::rules::level_ids::kCatacombsLevel4 || quest::bit(bits, kQuest, 0) || quest::bit(bits, kQuest, 15)) return;
            andy.in_lair(bits, player.id);
            quest::set(bits, kQuest, 13); quest::set(bits, kQuest, 1);
            open_act(1);
        });
        std::vector<int> credited;
        each_in_game([&](Player& player, int) { if (player.party >= 0 && quest::bit(quests(), kQuest, 13)) credited.push_back(player.party); });
        each_in_game([&](Player& player, int their_act) {
            auto& bits = quests();
            if (!std::ranges::contains(credited, player.party) || their_act != 0 || quest::bit(bits, kQuest, 0) || quest::bit(bits, kQuest, 1)) return;
            andy.cain.add(player.id); andy.akara.add(player.id); andy.kashya.add(player.id);
            quest::set(bits, kQuest, 13); quest::set(bits, kQuest, 1);
            open_act(1);
        });
        each_in_game([&](Player&, int) {
            auto& bits = quests();
            if (!quest::bit(bits, kQuest, 0) && !quest::bit(bits, kQuest, 1)) quest::set(bits, kQuest, 14);
            if (quest::bit(bits, kQuest, 1) && quest::bit(bits, kQuest, 13)) class_cue("act1_complete_andariel", d2d::rules::quest_line_due(0x21, now_ms));
        });
        if (!first) return;
        music_cue("music_quest_andariel");
        d2d::log::info("Sisters to the Slaughter: Andariel is dead, return to Warriv");
    }

// Mephisto's death hook (a3q6, FUN_005bc8b0: record slot +0xc0). The
// killer without word 0x16 bit 0, and each other player in the Durance's
// third level without bits 0 and 0xb (FUN_005bc190), gets bits 0xd, 0 and
// 0xb and progression diff x 4 (5 in LoD) + 3 (FUN_005bc140 ->
// FUN_00538680); each that hadn't bit 0xb owes a Mephisto's Soulstone
// (record +0x1c): that many "mss " drop from him (FUN_00559a30,
// Loot::put's drop_spot). The record's state goes to 6 first, open or
// not (0x5bc8e5), its data +0xc to 2;
// the hellgate (InitFn 44 put its id at +4) to mode 1, its event 1
// FrameCnt1 + 1 frames on taking it to mode 2 (FUN_00581490).
auto World::mephisto_died(const Fight::Kill& kill, std::uint32_t now_ms) -> void {
        guardian.mephisto_dead();
        each_player([&](Player& player) { guardian.killed(player.id); });   // the killer and each player in the level: one level in co-op
        guardian.arm_log();   // 12 ticks on, the log 4 (0x5bc9d6 -> 0x5bc720)
        music_cue("music_quest_mephisto");
        bridge_check = now_ms + 24 * kTickMs;
        int owed = 0;
        // The record open (+9): the killer (none for a monster's kill) and each on level 102 without bits 0 and 0xb, then
        // the party of each with bit 0xd (LAB_005bc7c0 -> FUN_005bc750): a member in Act 3 without bit 0 gets the same
        // and owes one more stone, held or not; then bit 14 for whoever has neither bit 0 nor 0xb (LAB_005bc810) and
        // unit event 0x42 to each with bit 0xd (LAB_005bc870).
        if (guardian.open) {
            const auto has = [&](int bit) { return d2d::rules::quest::bit(quests(), 0x16, bit); };
            const auto credit = [&] {
                for (const int bit : { 0xd, 0, 0xb }) d2d::rules::quest::set(quests(), 0x16, bit);
                open_act(3);
            };
            each_in_game([&](Player& player, int) {
                const bool had_stone = has(0xb);
                if (has(0)) return;
                if (player.id != kill.killer && (level_of(player)->id != d2d::rules::level_ids::kDuranceOfHateLevel3 || had_stone)) return;
                credit();
                owed += had_stone ? 0 : 1;
            });
            std::vector<int> credited;
            each_in_game([&](Player& player, int) { if (player.party >= 0 && has(0xd)) credited.push_back(player.party); });
            each_in_game([&](Player& player, int their_act) {
                if (their_act != 2 || !std::ranges::contains(credited, player.party) || has(0)) return;
                credit();
                ++owed;
            });
            each_in_game([&](Player&, int) {
                if (!has(0) && !has(0xb)) d2d::rules::quest::set(quests(), 0x16, 14);
                if (has(0xd)) class_cue("act3_complete_guardian", d2d::rules::quest_line_due(0x42, now_ms));
            });
        }
        for (int stone = 0; stone < owed; ++stone) loot.put({ .code = "mss" }, kill.x, kill.y, kill.level, fight.spawning.game, now_ms);
        if (const Level* durance = game_data->level(d2d::rules::level_ids::kDuranceOfHateLevel3)) {
            const auto gate = std::ranges::find(durance->npcs, d2d::rules::object_ids::kHellgate, &Npc::object_id);
            if (gate != durance->npcs.end()) doors[{ durance, int(gate - durance->npcs.begin()) }] = Door{ 1, now_ms };
        }
        d2d::log::info("The Guardian: Mephisto is dead, the hellgate opens");
    }

// The hellgate's event 1 (mode 1 -> 2 at FrameCnt1 + 1 frames) and the
// bridge's event 7 (FUN_005bcac0, every 24 frames): with Mephisto dead and
// the first player in its own room (its room's units, room +0x74) within
// 18 of it (FUN_00641530), mode 0 -> 1 (it rises), and at the next 1 -> 2,
// its collision lifted (FUN_00623830: no HasCollision2). The checks run
// while the party's on its level (game.exe: while its room's up).
auto World::mephisto_bridge(std::uint32_t now_ms) -> void {
        if (!guardian.dead || level->id != d2d::rules::level_ids::kDuranceOfHateLevel3) return;
        for (std::size_t i = 0; i < level->npcs.size(); ++i) {
            const auto& gate = level->npcs[i];
            // 0x5bcb90, 0x5bcbf0: the bridge's InitFn and the hellgate's.
            if (gate.object_id == d2d::rules::object_ids::kHellgate && !doors.contains({ level, int(i) })) doors[{ level, int(i) }] = Door{ 2, now_ms };   // InitFn 44: the record's 2 at a join
            const auto state = doors.find({ level, int(i) });
            if (gate.object_id == d2d::rules::object_ids::kHellgate && state != doors.end() && state->second.mode == 1
                && now_ms - state->second.when >= std::uint32_t(gate.op_frames + 1) * kTickMs)
                state->second = Door{ 2, now_ms };
        }
        if (now_ms < bridge_check) return;
        bridge_check = now_ms + 24 * kTickMs;
        for (std::size_t i = 0; i < level->npcs.size(); ++i) {
            const auto& bridge = level->npcs[i];
            if (bridge.object_id != d2d::rules::object_ids::kMephistoBridge) continue;
            auto& state = doors.try_emplace({ level, int(i) }, Door{ 0, 0 }).first->second;
            const int bridge_room = room_of(*level, bridge.x, bridge.y);
            const auto by_bridge = [&](const auto& player) {
                const int off_x = int(std::floor(player->player.x * 5)) - int(std::floor(bridge.x * 5)), off_y = int(std::floor(player->player.y * 5)) - int(std::floor(bridge.y * 5));
                return room_of(*level, player->player.x, player->player.y) == bridge_room && d2d::rules::unit_distance(off_x, off_y, 2, bridge.size_x) < 18;
            };
            if (state.mode == 2 || std::ranges::none_of(players, by_bridge)) continue;
            state = Door{ state.mode + 1, now_ms };
            if (state.mode == 2) set_footprint(*level, bridge, false);
            d2d::log::info("The Guardian: the bridge {}", state.mode == 1 ? "rises" : "is up");
        }
    }

// Blood Raven's death hook (FUN_00590ec0): each player near her body
// (FUN_00590c40: in its room or one next to it) takes part, then each with
// bit 13 brings their party in Act 1 (LAB_00590e70 -> LAB_00590d60), the rest heard of it
// (LAB_00590dd0: bit 14); each with bit 13 says act1_complete_burial
// (LAB_00590e30, voice 0x22).
auto World::blood_raven_died(const Fight::Kill& kill, std::uint32_t now_ms) -> void {
        if (!burial.open) return;
        each_player([&](Player& player) { if (level->id == d2d::rules::BurialQuest::kBurial && near_room(kill.x, kill.y, player.player.x, player.player.y)) burial.killed(quests(), true); });
        party_bits_all(d2d::rules::BurialQuest::kQuest, { 13, 1 });
        each_in_game([&](Player&, int) { burial.killed(quests(), false); });
        bool any = false;
        each_in_game([&](Player&, int) { if (d2d::rules::quest::bit(quests(), d2d::rules::BurialQuest::kQuest, 13)) { class_cue("act1_complete_burial", d2d::rules::quest_line_due(0x22, now_ms)); any = true; } });
        if (!any) return;
        music_cue("music_quest_bloodraven");
        d2d::log::info("Sisters' Burial Grounds: Blood Raven is dead, return to Kashya");
    }

// The Cube's Transmute (FUN_005665f0 / FUN_00565ab0, rules/cube.hpp): the
// first recipe the Cube's items answer; what it makes; every item in the
// Cube gone (FUN_00564f30); the new ones into the Cube (FUN_00560200:
// rules::free_spot, a player's best fit), else at the feet. The Horadric
// Staff made: its quest's bit 11 (FUN_0059e5c0). Anything made, the Cow
// Portal too, ends in the player's unit event 4 (FUN_00553380 at
// 0x566439, after FUN_00564f30): the client's class voice (FUN_004cb9c0,
// table 0x4cbd7c) plays sound 0xb, cursor_convert_item, with no unit.
// Nothing plays at a recipe found: no server call sends event 3 (sound 0xa,
// cursor_convert_ready), and the Transmute button's release (FUN_0048a190)
// plays none.
auto World::transmute(std::uint32_t now_ms) -> void {
        using d2d::d2s::Item;
        std::vector<const Item*> cube;
        for (const auto& item : actor->character.items)
            if (item.location == d2d::d2s::item_location::kStored && item.panel == d2d::d2s::item_panel::kCube) cube.push_back(&item);
        d2d::rules::CubeMatch match;
        const int diff = actor->character.header.active_difficulty();
        const int row = d2d::rules::cube_recipe(game_data->rules, game_data->cube_recipes, cube, diff, actor->character.expansion, actor->character.header.cls, match);
        if (row < 0) { d2d::log::info("transmute: nothing ({} items)", cube.size()); return; }
        const auto& recipe = game_data->cube_recipes[std::size_t(row)];
        // A portal (output kind 1..3, FUN_00565ab0's table 0x6e11c8): made, the
        // inputs go; refused, they stay (rules::CainQuest::cow_portal_opens).
        if (const int kind = recipe.outputs[0].kind; kind >= d2d::rules::cube_out::kCowPortal && kind <= d2d::rules::cube_out::kFinale) {
            const Level* farm = game_data->level(d2d::rules::level_ids::kMooMooFarm);
            if (kind != d2d::rules::cube_out::kCowPortal || !farm || farm->ds1.width() == 0
                || !d2d::rules::CainQuest::cow_portal_opens(quests(), cow_portal_opened, actor->character.expansion, level->id)) {
                d2d::log::info("transmute: {} refused", recipe.description);
                return;
            }
            // FUN_00594140: a spot by the player (FUN_00545340: size 3, mask
            // 0x400, 100 rings, Level::free_area), then FUN_0056d130's own
            // (portal_spot) from it; none: refused. Its twin at the farm's
            // portal spot (FUN_0056cf40).
            const auto by_player = level->free_area(int(std::floor(actor->player.x * 5)), int(std::floor(actor->player.y * 5)), 3, 0x400, 100);
            const auto opened_at = by_player ? portal_spot(*level, (float(by_player->first) + 0.5f) / 5, (float(by_player->second) + 0.5f) / 5) : std::nullopt;
            if (!opened_at) { d2d::log::info("transmute: {} refused (no room)", recipe.description); return; }
            cow_portal_opened = true;
            const auto [spot_x, spot_y] = *opened_at;
            portal[kCowPortal] = { level, spot_x, spot_y, now_ms };
            const auto [to_x, to_y] = farm->portal_spot.first >= 0 ? farm->nearest_free(farm->portal_spot.first, farm->portal_spot.second)
                                                                  : farm->nearest_free(float(farm->ds1.width()) / 2, float(farm->ds1.height()) / 2);
            portal[kCowPortal + 1] = { farm, to_x, to_y, now_ms };
            std::erase_if(actor->character.items, [](const Item& item) { return item.location == d2d::d2s::item_location::kStored && item.panel == d2d::d2s::item_panel::kCube; });
            cues.cue(d2d::rules::sound_ids::kCursorConvertItem, now_ms, actor->player.x, actor->player.y);
            cues.cue("object_townportal", now_ms, spot_x, spot_y);
            d2d::log::info("transmute: the Cow Portal opens");
            return;
        }
        auto made = d2d::rules::cube_make(game_data->rules, recipe, match, cube, int(actor->character.stats.get(d2d::d2s::kLevel)), actor->character.expansion, diff,
                                          fight.spawning.game, &loot.found_uniques);
        if (!made.made) { d2d::log::info("transmute: {} made nothing", recipe.description); return; }
        cues.cue(d2d::rules::sound_ids::kCursorConvertItem, now_ms, actor->player.x, actor->player.y);
        std::erase_if(actor->character.items, [](const Item& item) { return item.location == d2d::d2s::item_location::kStored && item.panel == d2d::d2s::item_panel::kCube; });
        const auto& layout = game_data->cube_layout;
        for (auto& item : made.items) {
            if (item.code == "hst") {             // FUN_0059e5c0 -> FUN_0059b660 (its jingle is the orifice's)
                d2d::rules::quest::set(quests(), d2d::rules::HoradricStaffQuest::kQuest, 11);
                staff.made();
                arcane.staff_made(quests());
            }
            std::vector<const Item*> placed;
            for (const auto& other : actor->character.items)
                if (other.location == d2d::d2s::item_location::kStored && other.panel == d2d::d2s::item_panel::kCube) placed.push_back(&other);
            const auto [width, height] = d2d::rules::item_size(game_data->rules, item.code);
            std::optional<Item> held_item = std::move(item);
            held_item->id = -1;
            if (const auto [column, cell_row] = d2d::rules::free_spot(game_data->rules, placed, layout.cols, layout.rows, width, height, true);
                column < 0 || !d2d::rules::put_in_grid(game_data->rules, actor->character.items, held_item, d2d::d2s::item_panel::kCube, layout.cols, layout.rows, column, cell_row))
                loot.place(std::move(*held_item), actor->player.x, actor->player.y, now_ms);
        }
        d2d::log::info("transmute: {} ({} made)", recipe.description, made.items.size());
    }

// The way down to Duriel (FUN_0059d870): object 100 13 subtiles left of the
// orifice and 3 down (FUN_00555230), in the true tomb. Mode 1, its opening
// (FUN_00624690(unit, 1), 0x59d986), unless the staff went in in an earlier
// game (data +0xc, 0x59d976): then mode 2, open already, so its born time
// goes back by the opening's length.
auto World::durielportal_open(std::uint32_t now_ms) -> void {
        const Level* tomb = game_data->level(tombs.true_tomb);
        if (!tomb) return;
        const auto orifice = std::ranges::find(tomb->npcs, d2d::rules::operate_fn::kOrifice, &Npc::operate_fn);
        if (orifice == tomb->npcs.end()) return;
        const std::uint32_t opened_ms = tombs.later ? std::uint32_t(std::max(object_op_ticks(game_data->duriel_portal), 0)) * kTickMs : 0;
        portal[6] = { tomb, orifice->x - 13.f / 5, orifice->y + 3.f / 5, now_ms - opened_ms };
        d2d::log::info("The Seven Tombs: the way down to Duriel opens");
    }

// The way to the Canyon of the Magi (FUN_0056d130: object 60 to level 46):
// by the player (FUN_00545340's search: the nearest free spot), its twin at
// the Canyon's portal spot.
auto World::canyon_portal(std::uint32_t now_ms) -> void {
        const Level* canyon = game_data->level(d2d::rules::ArcaneQuest::kCanyon);
        const auto [spot_x, spot_y] = level->nearest_free(actor->player.x, actor->player.y + 0.6f);
        portal[4] = { level, spot_x, spot_y, now_ms };
        if (canyon && canyon->ds1.width() > 0) {
            const auto [to_x, to_y] = canyon->portal_spot.first >= 0 ? canyon->nearest_free(canyon->portal_spot.first, canyon->portal_spot.second)
                                                                    : canyon->nearest_free(float(canyon->ds1.width()) / 2, float(canyon->ds1.height()) / 2);
            portal[5] = { canyon, to_x, to_y, now_ms };
        }
        cues.cue("object_townportal", now_ms, spot_x, spot_y);
        d2d::log::info("The Arcane Sanctuary: the way to the Canyon of the Magi");
    }

// Radament's death hook (FUN_00599020): each player near his body
// (FUN_00598e20: in its room or one next to it) takes part (13, 1, 5) and
// brings their party in Act 2 (FUN_00598d40), the rest heard of it
// (LAB_00598dc0); a book each for those due one without one drops at him
// (LAB_00598fa0, FUN_00559a30).
auto World::radament_died(const Fight::Kill& kill, std::uint32_t now_ms) -> void {
        if (!radament.open) return;
        int books = 0;
        bool any = false;
        const auto by_kill = [&](const Player& player) { return level_of(player) == level && level->id == d2d::rules::RadamentQuest::kLair && near_room(kill.x, kill.y, player.player.x, player.player.y); };
        const auto credit = [&](bool took_part) {
            const auto result = radament.killed(quests(), game_bits, took_part, carries("ass"));
            books += result.books;
            if (result.took_part) { class_cue("act2_complete_radament", d2d::rules::quest_line_due(0x32, now_ms)); any = true; }
        };
        constexpr int kRadament = d2d::rules::RadamentQuest::kQuest;
        std::vector<int> credited;
        each_player([&](Player& player) {
            if (!by_kill(player)) return;
            const bool had = d2d::rules::quest::bit(quests(), kRadament, 0) || d2d::rules::quest::bit(quests(), kRadament, 1);
            credit(true);
            if (!had && d2d::rules::quest::bit(quests(), kRadament, 13) && player.party >= 0) credited.push_back(player.party);
        });
        each_in_game([&](Player& player, int their_act) {
            if (their_act != 1 || !std::ranges::contains(credited, player.party) || d2d::rules::quest::bit(quests(), kRadament, 0) || d2d::rules::quest::bit(quests(), kRadament, 1)) return;
            for (const int bit : { 13, 1, 5 }) d2d::rules::quest::set(quests(), kRadament, bit);
        });
        each_in_game([&](Player& player, int) { if (!by_kill(player)) credit(false); });
        for (int i = 0; i < books; ++i) loot.put({ .code = "ass" }, kill.x, kill.y, kill.level, fight.spawning.game, now_ms);
        if (any) music_cue("music_quest_radament");
        if (radament.state == 4) d2d::log::info("Radament's Lair: Radament is dead, return to Atma");
    }

// (x, y) in the room of (from_x, from_y) or one next to it (FUN_00463740).
auto World::near_room(float from_x, float from_y, float x, float y) const -> bool {
        const auto subtile = [](float cell) { return int(std::floor(cell * 5)); };
        return room_near_holds(*game_data, fight.spawning, *level, subtile(from_x), subtile(from_y), subtile(x), subtile(y));
    }

auto World::hire_list(int list_act) -> std::vector<d2d::rules::HireEntry>& {
        auto& entries = hire_lists[std::size_t(list_act)];
        if (std::ranges::none_of(entries, d2d::rules::for_hire))      // FUN_00577010 -> FUN_00576070
            entries = d2d::rules::hire_entries(d2d::rules::hire_names(game_data->rules, actor->character.expansion, list_act),
                                               fight.spawning.proxy);
        return entries;
    }

auto World::hire_offers(int list_act) const -> std::vector<d2d::rules::MercOffer> {
        std::vector<d2d::rules::MercOffer> offers;
        const int clvl = int(actor->character.stats.get(d2d::d2s::kLevel));
        for (const auto& entry : hire_lists[std::size_t(list_act)])
            if (d2d::rules::for_hire(entry))
                if (auto offer = d2d::rules::merc_offer(game_data->rules, actor->character.expansion, list_act, actor->character.header.active_difficulty(), clvl, entry)) offers.push_back(*offer);
        return offers;
    }

// Kashya's reward (FUN_00579180): the first offer of her hire list as the
// merc, free — none if there's a merc already (LoD: even a dead one).
// The offer leaves the list (packet 0x50 subtype 2).
// The list is rolled by then: talking to her rolls it (World::tick, as
// FUN_00572c10 -> FUN_00576770), and her line 92 comes only in a talk.
auto World::kashya_merc() -> void {
        const auto& header = actor->character.header;
        if (header.merc_seed && (actor->character.expansion || !header.merc_dead)) return;
        auto& entries = hire_list(0);
        const auto offers = hire_offers(0);
        const auto first = std::ranges::find_if(entries, d2d::rules::for_hire);
        if (offers.empty() || first == entries.end()) return;
        auto offer = offers.front();
        offer.cost = 0;
        d2d::rules::hire(offer, actor->character.header, actor->character.stats);
        first->hired = true;
        spawn_merc();
        d2d::log::info("Sisters' Burial Grounds: Kashya's reward, a mercenary");
    }

// The Countess's death hook (FUN_00595710), the record open: every player
// without bit 0 takes part in cellar 5 (FUN_00594f10: bits 13 and 0, unit
// event 0x25: their complete_tower line held for the treasure's end,
// Player::tower_line_held), else gets bit 14; then each with bit 13 brings
// their party in Act 1 without bit 0, bits 13 and 0 (LAB_005953d0 ->
// LAB_00595370), and bit 14 goes to whoever still lacks bit 0 (LAB_00595320).
// Her drop is her SuperUniques TC's (negative picks: an item and a rune roll).
auto World::countess_died(std::uint32_t now_ms) -> void {
        // 0x595420: bits 13 and 0 to each listed player without them.
        bool quest_kill = false;
        each_in_game([&](Player& player, int) {
            if (!tower.killed(quests(), level_of(player)->id == d2d::rules::TowerQuest::kCellar, player.id)) return;
            player.tower_line_held = now_ms;
            player.events.push_back(ev::MusicCue{ .back_ms = d2d::rules::quest_music_event(0x25)->back * 40 });   // 0x4cbaad: no jingle, the music off 1500 ticks
            quest_kill = true;
        });
        if (tower.active) {   // every player: the party of each with bit 13 (LAB_005953d0), then bit 14 (LAB_00595320)
            constexpr int kTower = d2d::rules::TowerQuest::kQuest;
            std::vector<int> credited;
            each_in_game([&](Player& player, int) { if (player.party >= 0 && d2d::rules::quest::bit(quests(), kTower, 13)) credited.push_back(player.party); });
            each_in_game([&](Player& player, int their_act) {
                if (their_act != 0 || !std::ranges::contains(credited, player.party) || d2d::rules::quest::bit(quests(), kTower, 0)) return;
                d2d::rules::quest::set(quests(), kTower, 13);
                d2d::rules::quest::set(quests(), kTower, 0);
            });
            each_in_game([&](Player&, int) { if (!d2d::rules::quest::bit(quests(), kTower, 0)) d2d::rules::quest::set(quests(), kTower, 14); });
        }
        tower_treasure_made();
        if (quest_kill) d2d::log::info("The Forgotten Tower: the Countess is dead");
    }

// Her treasure (FUN_005954f0, at her death and as InitFn 47 lists a chest;
// dead and not yet made: d+0x118 / 0x119): a towerchestspawner (missile
// 332) at each chest listed so far (tower.chests: only those whose rooms
// came up), none for one listed after.
// The invisible owner (monster 326 at her death spot, FUN_005b2f20)
// only owns the spawners, which d2d plays without one.
// 0x5956c0: its timer, till they are made.
auto World::tower_treasure_made() -> void {
        const Level* cellar = game_data->level(d2d::rules::TowerQuest::kCellar);
        if (!tower.dead || tower.treasure || tower.chests.empty() || !cellar) return;
        tower.treasure = true;
        for (const int chest : tower.chests) treasure.push_back({ cellar, chest, d2d::rules::TowerQuest::kTreasureLife, d2d::rules::Rng{ fight.spawning.game.next() } });
    }

// The towerchestspawner's frame (FUN_005af300; Missiles.txt row 332:
// Range 400, LevRange 1, Param1 150, Param2 2, Param3 5; made at level 1,
// FUN_0056ede0's [0xc], so 401 frames). At Range - Param1 left the
// chest opens (FUN_00585e00, mode 0 only): the act's chest class three
// times with quality forced magic (FUN_00585b90, EDX 4), then two each of
// hp / mp by act (+2 past normal: 0x731f4c / 0x731f60, FUN_00558450 /
// FUN_005584c0), then mode 2. From then on every Param2 * 4 frames a gold
// pile at the area level, rand(2r + 1) - r subtiles off (r = Param3).
// The rounds roll off the chest's unit seed (chest_round), the piles' offsets
// off the spawner's own. At 1 left, unit event 0x5c on the chest (0x5af381):
// the client (FUN_004cbde0 -> FUN_004dce10) plays the line the Countess's
// 0x25 held, 25 sound ticks (1 s) on, if that came under 1500 ticks (60 s)
// ago (FUN_004dcaa0); later, the line's dropped. The 0x25 turned the music
// off for those 1500 ticks (FUN_004dcd40 -> FUN_004ba8f0); the 0x5c brings
// it back 0x32 ticks after the line (FUN_004dce10).
// A missile frames while its room's up, whoever's on the level; the chests'
// rooms came up to be listed, and d2d's rooms stay up, so it runs from any
// level, its drops kept on the cellar's floor (Loot::put's `onto`).
auto World::tower_treasure(std::uint32_t now_ms) -> void {
        using Tower = d2d::rules::TowerQuest;
        for (auto& spawner : treasure) {
            if (!spawner.level || spawner.left <= 0 || std::size_t(spawner.npc) >= spawner.level->npcs.size()) continue;
            const Level& cellar = *spawner.level;
            const auto& chest = cellar.npcs[std::size_t(spawner.npc)];
            const int diff = std::clamp(actor->character.header.active_difficulty(), 0, 2);
            const auto& area_levels = game_data->area_level;
            auto alvl = [&](int id) { return std::size_t(id) < area_levels.size() ? area_levels[std::size_t(id)][std::size_t(diff)] : 1; };
            const int here = alvl(cellar.id);
            if (spawner.left == Tower::kTreasureFrames - Tower::kTreasureOpen && !operated.contains({ &cellar, spawner.npc })) {
                const auto [low, high] = d2d::rules::kChestLevels[0];
                const auto treasure_class = d2d::rules::chest_tc(0, diff, here, alvl(low), alvl(high));
                std::vector<d2d::rules::Drop> drops;
                for (int round = 0; round < 3; ++round) d2d::rules::chest_round(game_data->rules, treasure_class, chest.seed, drops, 4, chest_place(chest, here, now_ms, &cellar));
                for (const auto* code : { "hp", "hp", "mp", "mp" }) {
                    drops.push_back({ std::string(code) + (diff ? "3" : "1") });
                    loot.put(drops.back(), chest.x, chest.y, here, fight.spawning.game, now_ms, false, 0, &cellar);
                }
                operated[{ &cellar, spawner.npc }] = now_ms;
                d2d::log::info("The Forgotten Tower: the Countess's chest opens ({} drops)", drops.size());
            }
            if (spawner.left < Tower::kTreasureFrames - Tower::kTreasureOpen && spawner.left % (Tower::kTreasureEvery * 4) == 0) {
                const int radius = Tower::kTreasureRadius;
                const float off_x = float(spawner.seed(2 * radius + 1) - radius) / 5, off_y = float(spawner.seed(2 * radius + 1) - radius) / 5;
                const auto [spot_x, spot_y] = cellar.nearest_free(chest.x + off_x, chest.y + off_y);
                loot.put({ .code = "gld" }, spot_x, spot_y, here, fight.spawning.game, now_ms, false, 0, &cellar);
            }
            if (spawner.left == 1)
                each_in_game([&](Player& player, int) {   // split levels: whoever heard her, on any level
                    if (const auto held = std::exchange(player.tower_line_held, std::nullopt); held && now_ms - *held < 60'000) {
                        class_cue("act1_complete_tower", now_ms + 1'000);
                        player.events.push_back(ev::MusicCue{ .back_ms = (25 + 0x32) * 40 });   // FUN_004dce10: the music back 0x32 ticks after the line
                    }
                });
            --spawner.left;
        }
    }

// Tristram Cain's AI (FUN_005e7880), a think each time he stops: the
// first (FUN_005e77a0, AI command 3 still empty) notes where he stands
// (FUN_005944b0) and heads 3 subtiles on (x + 3, y + 3), stand 1; up to 6 goes while more than 1 off; then the town
// portal (FUN_005943b0: object 189, ECX 2 / EDX 0xbd to FUN_00555230)
// at the noted spot, in the room near his own that holds it
// (FUN_00463740); none does: the spot moves on 3 subtiles on each axis
// and no portal opens. Then back to the portal (FUN_00594450: his own
// spot when there's none) for up to 6 more thinks, stepping in
// (FUN_005944f0: camp Cain due). The portal closes (S1) and stays in its
// mode 4 (S2): nothing removes the object (rules::CainQuest::portal_mode).
// A first think with the spot noted already (a second Cain unit on the
// record, FUN_005944b0 returns 0) takes FUN_005944f0 for it: camp Cain due
// (CainQuest::note_spot); then his life goes (0x5e7829: FUN_00627260(unit,
// 6, 0, 0), stat 6 removed: CainWalk::lifeless) and he's put in mode 0xc
// (DD) at his own subtile (0x5e7844: FUN_005ddfc0 -> FUN_005a7c20, mode
// table 0x6e2260 row 12: its start at 0x5a7390). The same think's idle
// (FUN_005de080) finds him out of mode 1 and puts him back in NU
// (FUN_005a73e0), so he stands and the walk goes on from the spot noted
// (tools/emu/quest_cain_first_think.py runs FUN_005a7c20 and both mode
// starts for real: DD, then NU). DD's start (0x5a7390) runs the death
// steps (FUN_005a6520) with the request's direction byte +0x14, which
// FUN_005a7e60 leaves 0 (only +0x15 is set, 100): path facing +0x64 and
// +0x65 = 0 (FUN_006488a0), kept by NU (tools/emu/cain_death_start.py).
// Its other steps act on records d2d's Cain doesn't carry: no aura
// (unit +0xa4), leader or targeters (FUN_0058f6c0, FUN_005b1a90), and AI
// events 2, 3 (FUN_005738d0), 8 and 9 dropped, event 2 set again by the
// idle (cain_walk.next). FUN_00649f70(unit, 1) clears the ordinary unit
// footprint and leaves a 3x3 0x8000 corpse-grid stamp; the same think's
// NU start stamps the ordinary footprint again, so both remain. The
// normal portal-entry branch also takes life and starts DD, without NU.
// The death steps' unit changes (FUN_005a6520), each with nothing to change
// on d2d's Cain: his chat node (+0xa4, an overhead line: none on a world NPC)
// freed with flag 0x100; flags 0x4, 0x8 and 0x8000 cleared (0x4 / 0x8 are what
// a missile's unit filter FUN_005a8730 asks for: world NPCs are no missile's
// units here, so he's never hit before or after); 0x2 cleared only under a
// hide state (FUN_0063a320) and the state lists moved (FUN_00639fb0): he holds
// none.
auto World::cain_step(std::uint32_t now_ms, float /* elapsed: a step is a frame */) -> void {
        if (cain_walk.npc < 0 || level->id != d2d::rules::CainQuest::kTristram || std::size_t(cain_walk.npc) >= npc_states.size()) return;
        const auto& npc = level->npcs[std::size_t(cain_walk.npc)];
        auto& unit = npc_states[std::size_t(cain_walk.npc)];
        if (unit.walking) {
            unit.walking = walk_on(*level, unit, path_velocity(int(npc.velocity)));
            if (unit.walking) return;
            unit.path.clear();
        }
        if (now_ms < cain_walk.next) return;
        // 0x5def30: the walk asked for.
        const auto cell = [](int subtile) { return (float(subtile) + 0.5f) / 5; };
        const int at_x = int(std::floor(unit.x * 5)), at_y = int(std::floor(unit.y * 5));
        const auto walk = [&](int x, int y) {
            unit.walking = set_off(*level, unit, cell(x), cell(y), false);
        };
        // FUN_005a6520 -> FUN_00649f70(unit, 1): the corpse mark (collision
        // type 0x8000 at width 5, FUN_00648c30) is a persistent grid bit, separate from the ordinary footprint NU
        // puts back. Its only d2d reader is a door's 0x8000 blocker test.
        const auto death_start = [&] {
            cain_walk.lifeless = true;                              // FUN_00627260(unit, 6, 0, 0)
            const int width = level->ds1.width() * 5, height = level->ds1.height() * 5;
            if (!npc.composite_death)                                                                   // FUN_00649f70: compositeDeath skips the stamp
                for (int row = -1; row <= 1; ++row)
                    for (int column = -1; column <= 1; ++column) {
                        const int corpse_x = at_x + column, corpse_y = at_y + row;
                        if (corpse_x >= 0 && corpse_y >= 0 && corpse_x < width && corpse_y < height)
                            level->walk[std::size_t(corpse_y) * std::size_t(width) + std::size_t(corpse_x)] |= 0x8000;
                    }
        };
        const auto off = [&](int x, int y) { return d2d::rules::ai_distance(x - at_x, y - at_y); };
        if (cain_walk.stage < 0) {
            unit.hidden = false;
            if (cain.note_spot(at_x, at_y)) { cain_walk.spot_x = at_x; cain_walk.spot_y = at_y; }   // FUN_005944b0, else FUN_005944f0 (FUN_005e77a0)
            else {                                                                                      // the spot noted before stays
                cain_walk.spot_x = cain.spot_x; cain_walk.spot_y = cain.spot_y;
                death_start();                                                                           // FUN_00627260, DD, then NU (FUN_005de080)
                face(unit, missile_direction(0, 16));                                                   // FUN_005a6520: the request's +0x14, 0 (FUN_005a7e60)
            }
            cain_walk.x = at_x + 3; cain_walk.y = at_y + 3;
            cain_walk.stage = 1;
            cain_walk.next = now_ms + 40;
            return;
        }
        if (cain_walk.stage < 2) {
            if (off(cain_walk.x, cain_walk.y) > 1 && cain_walk.tries < 6) { ++cain_walk.tries; walk(cain_walk.x, cain_walk.y); return; }
            if (room_near_holds(*game_data, fight.spawning, *level, at_x, at_y, cain_walk.spot_x, cain_walk.spot_y)) {
                cain_portal = { level, cell(cain_walk.spot_x), cell(cain_walk.spot_y), now_ms };
                cues.cue("object_townportal", now_ms, cain_portal.x, cain_portal.y);
                d2d::log::info("Search for Cain: Cain opens a portal at subtile ({}, {})", cain_walk.spot_x, cain_walk.spot_y);
            } else {
                cain_walk.spot_x += 3; cain_walk.spot_y += 3;
                cain.spot_x = cain_walk.spot_x; cain.spot_y = cain_walk.spot_y;                     // FUN_005943b0 moves the record's
            }
            cain_walk.stage = 2;
            cain_walk.next = now_ms + 20 * 40;
            return;
        }
        const bool opened = cain_portal.level == level;
        if (++cain_walk.stage < 8 && opened && off(cain_walk.spot_x, cain_walk.spot_y) != 0) { walk(cain_walk.spot_x, cain_walk.spot_y); return; }
        cain.portal_entered();
        death_start();                                                                                   // FUN_005e7880: life 0, DD; no following idle
        if (opened) cain_portal_closes = cain_portal.born + std::uint32_t(d2d::rules::CainQuest::portal_closed_frame(int((now_ms - cain_portal.born) / kTickMs))) * kTickMs;
        unit.hidden = true;
        cain_walk.npc = -1;
        d2d::log::info("Search for Cain: Cain has gone to the camp");
    }

// FUN_00558110: the cursor's item, then all the player's items.
// The acting player carries `code` (FUN_00558110): the item in hand, a
// quest item (Items +0x12a) only if the game's difficulty is at most its
// stat 0x164; else one in their items, a quest item with questdiffcheck
// (+0x12b) on that condition. A held Cube ("box", no questdiffcheck, no
// stat) so counts only in Normal, as in game.exe.
auto World::carries(std::string_view code) const -> bool {
        return carries(*actor, code);
    }

auto World::carries(const Player& player, std::string_view code) const -> bool {
        const int difficulty = actor->character.header.active_difficulty();
        const auto counts = [&](const d2d::d2s::Item& item, bool held) {
            if (item.code != code) return false;
            const auto found = game_data->rules.item_base.find(item.code);
            const bool quest = found != game_data->rules.item_base.end() && found->second.quest;
            if (!quest || (!held && !found->second.quest_diff)) return true;
            return difficulty <= std::max(d2d::d2s::quest_difficulty_of(item), 0);
        };
        return (player.held && counts(*player.held, true)) || std::ranges::any_of(player.character.items, [&](const auto& item) { return counts(item, false); });
    }

// Dispatches an item-entered-inventory event to each bound quest record.
auto World::item_event(std::string_view code, std::uint32_t now_ms, bool corpse) -> void {
        if (hosted_quests) return;
        d2d::rules::QuestBits corpse_bits{};                       // a corpse's records: new, clear
        auto& bits = corpse ? corpse_bits : quests();
        // A Bark Scroll (bks / bkd, a1q4's, FUN_00592e20): with +9, LAB_00592130
        // over the game's players (FUN_005537d0), whoever the event's player is.
        if (code == "bks" || code == "bkd") each_in_game([&](Player&, int) { cain.item_event(quests()); });
        // The Golden Bird's (g34 / j34, a3q4's, FUN_005ba6a0), the event's player's bits:
        // the bird state 3; the figurine state 1, and bit 6 with its line (unit event
        // 0x48, FUN_00553380 on that player: a corpse is a player unit of their class).
        using Bird = d2d::rules::GoldenBirdQuest;
        if ((code == Bird::kFigurine || code == Bird::kBird) && golden_bird.picked_up(bits, code == Bird::kBird)) class_cue("act3_find_jade", now_ms);
        // The Hellforge Hammer (hfh, a4q3's, LAB_005b5a90: the event's player's bits at
        // [edx + 0xc]). The soulstone's record (a4q1, 0x16) has no item event
        // (FUN_005b42b0 leaves +0xb0 null, FUN_005439a0 skips it).
        if (code == d2d::rules::HellforgeQuest::kHammer) hellforge.hammer_picked(bits);
        // Lam Esen's Tome (bbb, a3q1's +0xb0, FUN_005b7970): the event's player.
        if (code == d2d::rules::LamEsenQuest::kTome) lam_esen.picked_up(actor->id);
        // a2q2's (record 9's +0xb0, FUN_00599a30): Items.txt quest 10 binds tr1, vip, box and msf to it
        // (FUN_00555d20), and the event reaches it while its +0xa is set (FUN_005439a0; FUN_0059eb00 sets
        // it, FUN_00544410 clears it: closed_at_join). The scroll with bit 3 unset, the amulet, the Cube or
        // the shaft (the last through FUN_00599570) sends its log to the event's player (FUN_00544190, record 9:
        // S->C 0x5d) when FUN_00599510 passes, which is rules::quest_log_goes_to; the client makes the act test.
        // A corpse has fresh, clear quest bits, but FUN_0057f700 and FUN_00533850 copy its owner's client onto it
        // with FUN_00553180, so the packet goes to that owner (tools/emu/staff_corpse_news.py).
        using Staff = d2d::rules::HoradricStaffQuest;
        const bool staff_part = (code == "tr1" && !d2d::rules::quest::bit(bits, Staff::kQuest, 3)) || code == "vip" || code == "box" || code == "msf";
        if (staff_part && !closed_at_join[std::size_t(Staff::kQuest)] && d2d::rules::quest_log_goes_to(bits, Staff::kQuest)) {
            d2d::rules::QuestLogStates log{};                 // record 9's log as the View works it out (act2_log): the 0x5d's byte
            act2_log(log, bits);
            actor->events.push_back(ev::QuestNews{ Staff::kQuest, log[std::size_t(Staff::kQuest)] });
        }
        // Khalim's five parts (record 0x10's +0xb0, FUN_005b8210): its own
        // branch matrix chooses the packet state. FUN_005b81c0 resolves only
        // this event player's client, so the news belongs on the actor alone.
        using Khalim = d2d::rules::KhalimQuest;
        if (const auto state = khalim.pickup_log_state(bits, code, khalim_parts(*this))) actor->events.push_back(ev::QuestNews{ Khalim::kQuest, *state });
    }

// S->C 0x52's states (FUN_00546040): each record's +0xe8 or FUN_00543f90, no act test, 0 for a record whose own
// log (+0xb) is 0.
auto World::current_quest_logs(const d2d::rules::QuestBits& bits) const -> d2d::rules::QuestLogStates {
        d2d::rules::QuestLogStates states{};
        act1_log(states, bits);
        act2_log(states, bits);
        act3_log(states, bits);
        act4_log(states, bits);
        act5_log(states, bits);
        const auto shut = [&](const auto&... records) { ((records.log == 0 ? void(states[std::size_t(records.kQuest)] = 0) : void()), ...); };
        shut(den, burial, tools, cain, tower, andy, radament, tainted, arcane, summoner, tombs);   // a2q2's starts at 0xd (0x59eb00)
        shut(golden_bird, blade, khalim, temple, guardian, lam_esen, izual, hellforge, terror, siege, rescue, prison, betrayal, rite, eve);
        return states;
    }

// Event 5 (0x543db0 -> FUN_005439a0): an item the player dropped, to the records bound to it; only
// a3q1's has a handler (+0xb4, LAB_005b7a00: Lam Esen's Tome).
auto World::item_drop_event(std::string_view code) -> void {
        if (hosted_quests) return;
        if (code == d2d::rules::LamEsenQuest::kTome) lam_esen.dropped(actor->id);
    }

// FUN_005466b0(code, ilvl, quality): an item made into the player's
// inventory, left at their feet when there's no room.
auto World::give_item(std::string_view code, std::uint32_t now_ms, int ilvl, int quality) -> void {
        const std::size_t had = loot.ground.size();
        loot.put({ .code = std::string(code), .quality = quality }, actor->player.x, actor->player.y, ilvl, fight.spawning.game, now_ms);
        if (loot.ground.size() > had) {                // only what was made
            const auto before = item_ids_now();
            loot.take(loot.ground.size() - 1, now_ms);
            tome_add_new(before);                      // FUN_00560200 into page 0: FUN_0055c270
        }
    }

auto khalim_parts(const World& world) -> d2d::rules::KhalimQuest::Parts {
    using K = d2d::rules::KhalimQuest;
    return { world.carries(K::kEyeCode), world.carries(K::kBrainCode), world.carries(K::kHeartCode), world.carries(K::kFlailCode), world.carries(K::kWillCode) };
}

auto staff_items(const World& world) -> d2d::rules::HoradricStaffQuest::Items {
    return { world.carries("tr1"), world.carries("msf"), world.carries("box"), world.carries("vip"), world.carries("hst") };
}

// FUN_00544160: a quest item taken from the player, the cursor's first.
// FUN_00538680: act `act` (0-based) open, the save's progression at
// least difficulty x 4 (5 in LoD) + act.
auto World::open_act(int act) -> void {
        const int diff = actor->character.header.active_difficulty();
        actor->character.header.progression = std::uint8_t(std::max<int>(actor->character.header.progression, diff * (actor->character.header.expansion() ? 5 : 4) + act));
    }

// The player's class says `line` ("act1_complete_den": the sound
// <class>_act1_complete_den).
auto World::game_quest_done(std::size_t quest) const -> bool {
        const bool done[7] = { false, den.state >= 4, burial.state >= 4, tools.game_returned, cain.rescued_flag, tower.dead, andy.log == 0xd };
        return quest < 7 ? done[quest] : d2d::rules::quest::bit(game_bits, int(quest), 13);
    }

// The sound tick (FUN_004dcaa0): 62 ticks after the player's level changed,
// FUN_004cc270 looks it up once; a row's first level this game marks all of
// its levels, then speaks if its quest's to do (FUN_004a4180: open in this
// game, the game's flag 13 and the player's 0, 1 and 14 clear; the Den's
// log short of 5), the player's last swing sound (unit +0x7c, set by
// FUN_004cb6a0 as a swing mode starts) is over 62 ticks old and no class
// voice is playing (FUN_004b9c20).
// "No class voice playing": the class's last line still runs, its start
// plus its WAV's length (GameData::sound_ms), as FUN_004b9c20 finds it in
// the playing list (Sounds ids 0xb76..0x1230, state not 2).
auto World::find_voice(std::uint32_t tick_ms) -> void {
        constexpr std::uint32_t kWait = 62 * kTickMs;
        // FUN_004cb6a0 (FUN_004cc5b0's A1 / A2, a Barbarian's S3, an Assassin's S4; an SQ sequence plays
        // none) stamps the player's +0x7c as the swing mode starts.
        const int cls = actor->character.character_class;
        const int mode = actor->pmode;
        if ((mode == kModeA1 || mode == kModeA2 || (mode == kModeS3 && cls == d2d::d2s::kBarbarian) || (mode == kModeS4 && cls == d2d::d2s::kAssassin)) && fight.skill_sequence().empty())
            actor->swung_at = std::max(actor->swung_at, actor->player.mode_ms);
        if (level->id != actor->voice_level) { actor->voice_level = level->id; actor->voice_level_at = tick_ms; }
        if (actor->voice_level == actor->voice_checked || tick_ms - actor->voice_level_at < kWait) return;
        actor->voice_checked = actor->voice_level;
        const auto* row = d2d::rules::find_line(actor->voice_level);
        if (!row || std::size_t(actor->voice_level) >= actor->voice_found.size() || actor->voice_found[std::size_t(actor->voice_level)]) return;
        for (const int marked : row->levels)
            if (marked) actor->voice_found.set(std::size_t(marked));
        const auto& bits = actor->character.header.quests[std::size_t(std::clamp(actor->character.header.active_difficulty(), 0, 2))];
        const auto quest = std::size_t(row->quest);
        namespace q = d2d::rules::quest;
        if (closed_at_join[quest] || game_quest_done(quest) || q::bit(bits, row->quest, 0) || q::bit(bits, row->quest, 1) || q::bit(bits, row->quest, 14)) return;
        if (row->quest == d2d::rules::DenQuest::kQuest && den.log_state(bits) >= 5) return;
        if (actor->swung_at && (tick_ms < actor->swung_at || tick_ms - actor->swung_at <= kWait)) return;   // 0x3e < now - +0x7c to speak (FUN_004cc270)
        if (tick_ms < actor->voice_until) return;   // a line due or still playing
        class_cue(row->line, tick_ms);
    }

auto World::class_cue(std::string_view line, std::uint32_t at_ms) -> void {
        static constexpr std::array<const char*, 7> kClass{ "amazon", "sorceress", "necromancer", "paladin", "barbarian", "druid", "assassin" };
        if (actor->character.header.cls >= kClass.size()) return;
        const auto sound = std::format("{}_{}", kClass[actor->character.header.cls], line);
        const auto found = game_data->sound_index.find(sound);
        const std::uint32_t length = found == game_data->sound_index.end() ? 0 : game_data->sound_ms(found->second);
        actor->voice_until = std::max(actor->voice_until, at_ms + std::max<std::uint32_t>(length, 1));
        cues.cue_on(unit_key(kSoundOnPlayer, actor->id), sound, at_ms, actor->player.x, actor->player.y);
    }

// The client's quest music sequence (rules::QuestMusic, FUN_004dcd40).
auto World::music_cue(std::string_view sound) -> void {
        const auto found = game_data->sound_index.find(std::string(sound));
        if (found == game_data->sound_index.end()) return;
        ev::MusicCue music{ .sound = found->second };
        if (const auto row = d2d::rules::quest_music_jingle(sound)) {
            music.jingle_ms = row->jingle_at * 40; music.back_ms = row->back * 40; music.from_block = row->from_block;
        }
        actor->events.push_back(music);
    }

// The four client-side jingles (rules::QuestMusic's object rows): the
// client plays one only when the unit it looks for is in its player's
// room's near list (FUN_00620bb0 -> FUN_0065a620 walks FUN_00619790's).
auto World::music_cue_near(std::string_view sound, float x, float y) -> void {
        each_player([&](Player& player) { if (near_room(player.player.x, player.player.y, x, y)) music_cue(sound); });
    }

// A later player's quest joins (FUN_00546270's +0xd8 loop), each act's.

// FUN_00546270 for a later player: each record's +0xd8 (quests.md "Joins").
auto World::join_more() -> void {
        if (hosted_quests) return;
        tools.join_more(carries("hdm"));          // a1q3 LAB_005919d0 (a1q4's FUN_00592b90: CainQuest)
        staff.count(staff_items(*this));                         // a2q2 FUN_0059e970
        d2d::rules::SevenTombsQuest::join_more(quests());   // a2q6 LAB_0059d4d0
        lam_esen.join_more(carries(d2d::rules::LamEsenQuest::kTome));   // a3q1 LAB_005b7bc0 (a3q3 / a3q4's: BladeQuest, GoldenBirdQuest)
        using Bird = d2d::rules::GoldenBirdQuest;
        if (golden_bird.join_more(carries(Bird::kFigurine), carries(Bird::kBird))) send_golden_bird_recovery(*this, actor->id);
        d2d::rules::TerrorQuest::join_more(quests(), lead().character.header.expansion());   // a4q2 LAB_005b5030, the game's LoD (game +0x70) (a4q3's: HellforgeQuest)
        d2d::rules::RescueQuest::join_more(quests());                     // a5q2 LAB_00588450
        prison.join_more(quests(), betrayal.open, carries(d2d::rules::PrisonQuest::kPotionCode));   // a5q3 LAB_0058a1e0
        d2d::rules::EveQuest::join_more(quests());                        // a5q6 LAB_0058e3f0
    }

auto World::take_carried(std::string_view code) -> void {
        if (actor->held && actor->held->code == code) { actor->held.reset(); return; }
        if (const auto found = std::ranges::find(actor->character.items, code, &d2d::d2s::Item::code); found != actor->character.items.end()) actor->character.items.erase(found);
    }

// The tree (OperateFn 12) drops the scroll by it; the stones (9) light in
// the deciphered scroll's order, the fifth opening the way to Tristram at
// StoneLambda (x + 6, y - 3); the Gibbet (10) frees Cain.
// The order draws on the game's quest rng (game+0x10f4).
// Cain walks out (cain_step); with no room for him (FUN_00593290) a town
// portal pair (FUN_0056d130, object 0x3b) opens at x + 6, y + 6, linked only
// to its twin in the camp: nobody's own, the player's own portal stays.
auto World::cain_operate(int npc_index, std::uint32_t now_ms) -> void {
        using Cain = d2d::rules::CainQuest;
        const auto& object = level->npcs[std::size_t(npc_index)];
        const bool fresh = !operated.contains({ level, npc_index });
        auto& quest_bits = quests();
        if (object.operate_fn == d2d::rules::operate_fn::kInifussTree) {
            if (!cain.tree(quest_bits, carries("bks") || carries("bkd"))) return;
            class_cue("act1_find_tree", now_ms);   // FUN_00593af0: event 0x2d as the first scroll drops
            operated[{ level, npc_index }] = now_ms;
            loot.put({ .code = "bks" }, object.x, object.y, 1, fight.spawning.game, now_ms);
            d2d::log::info("Search for Cain: the Scroll of Inifuss");
            return;
        }
        if (object.operate_fn == d2d::rules::operate_fn::kGibbet) {
            const bool done = d2d::rules::quest::bit(quest_bits, Cain::kQuest, 0) || d2d::rules::quest::bit(quest_bits, Cain::kQuest, 1);
            if (!cain.gibbet(quest_bits, fresh)) {
                if (done && !hosted_quests && cain.active && !cain.resolved && cain.state < 6) class_cue("impossible_1", now_ms);   // 0x5935c9: unit event 0x13
                return;
            }
            class_cue("act1_rescue_cain", now_ms);   // FUN_00593290: unit event 0x30
            party_bits(d2d::rules::CainQuest::kQuest, { 13, 1 });     // the party in Act 1 (FUN_005930b0)
            operated[{ level, npc_index }] = now_ms;
            const auto found = std::ranges::find(level->npcs, d2d::rules::monster_ids::kCain, &Npc::hc_idx);
            const bool spawned = found != level->npcs.end();
            cain.rescued(spawned);
            // Over the players (FUN_00593130 / LAB_005931c0): those in Tristram neither done nor due, then the party of
            // each likewise, bits 13 and 1; the rest bit 14. One done already brings no one; the user did above.
            const int user = actor->id;
            const auto in_tristram = [&](const Player& player) {
                const auto& bits = quests();
                return level->id == Cain::kTristram && (player.id == user || (!d2d::rules::quest::bit(bits, Cain::kQuest, 0) && !d2d::rules::quest::bit(bits, Cain::kQuest, 1)));
            };
            kill_credit(d2d::rules::CainQuest::kQuest, 0, { 13, 1 }, in_tristram,
                        [&](Player&) {
                            auto& bits = quests();
                            if (!d2d::rules::quest::bit(bits, d2d::rules::CainQuest::kQuest, 0) && !d2d::rules::quest::bit(bits, d2d::rules::CainQuest::kQuest, 1)) {
                                d2d::rules::quest::set(bits, d2d::rules::CainQuest::kQuest, 13); d2d::rules::quest::set(bits, d2d::rules::CainQuest::kQuest, 1);
                            }
                        },
                        [&](Player&) {
                            auto& bits = quests();
                            if (!d2d::rules::quest::bit(bits, d2d::rules::CainQuest::kQuest, 0) && !d2d::rules::quest::bit(bits, d2d::rules::CainQuest::kQuest, 1))
                                d2d::rules::quest::set(bits, d2d::rules::CainQuest::kQuest, 14);
                        });
            if (spawned) cain_walk = { .npc = int(found - level->npcs.begin()), .next = now_ms + std::uint32_t(object.op_frames) * 40 };
            else open_portal_at(object.x + 6 / 5.f, object.y + 6 / 5.f, now_ms, int(kGibbetPortal));   // subtiles: a tile is 5   // a pair of its own: the player's stays
            d2d::log::info("Search for Cain: Cain is free");
            return;
        }
        if (!cain.ordered) {
            cain.stone_order(fight.spawning.quests.low, fight.spawning.quests.high);
            d2d::log::info("Search for Cain: the stones' order {} {} {} {} {}", cain.order[0], cain.order[1], cain.order[2], cain.order[3], cain.order[4]);
        }
        const int voice_throttle = cain.throttle;
        const auto lit = cain.stone(quest_bits, object.object_id, carries("bkd"), fresh);
        if (cain.throttle != voice_throttle && (voice_throttle & 0x3f) == 0
            && !d2d::rules::quest::bit(quest_bits, Cain::kQuest, 3) && !d2d::rules::quest::bit(quest_bits, Cain::kQuest, 4))
            class_cue("act1_find_cairn", now_ms);   // FUN_00593710: event 0x27, every 64th missing-scroll hint
        if (lit == Cain::Stone::none) return;
        operated[{ level, npc_index }] = now_ms;
        if (lit == Cain::Stone::lit) return;
        actor->character.items.erase(std::ranges::find(actor->character.items, std::string_view("bkd"), &d2d::d2s::Item::code));
        party_bits(Cain::kQuest, { 4 });                      // the party in Act 1 (LAB_005936b0)
        const auto lambda = std::ranges::find(level->npcs, 21, &Npc::object_id);
        const auto [spot_x, spot_y] = level->nearest_free(lambda == level->npcs.end() ? object.x : lambda->x + 6 / 5.f, lambda == level->npcs.end() ? object.y : lambda->y - 3 / 5.f);   // subtiles: a tile is 5
        // FUN_00593710 ends with FUN_0056ede0(.., 1, 0x120, x + 6, y - 3): missile
        // 288 (cairnstones) made at that spot (FUN_0059fa30 flag 1), its Range in frames.
        // Its do 17 (FUN_005af240) opens the portal with Param1 + Param5 of those left.
        // 0x5abe50: its end makes the portal.
        // It also drops cairnstonessky (1 to 6 lightning) around it (Fight::missile_tick's do 17), the operator's:
        // FUN_00593710 hands FUN_0056ede0 its operator (EDX = its argument +8, 0x593a19), skill 0 at level 1.
        // CollideFriend: one meeting the owner's side is spent on it, unharmed (Fight::world's missiles).
        tristram_due = { level, spot_x, spot_y, now_ms };
        if (const auto stones = game_data->missiles.find("cairnstones"); stones != game_data->missiles.end()) {
            tristram_due.born += std::uint32_t(std::max(stones->second.range - stones->second.param1 - stones->second.param5, 0)) * kTickMs;
            Missile flash{ &stones->second, spot_x, spot_y, 0, 0, 0, now_ms, now_ms + std::uint32_t(std::max(stones->second.range, 1)) * kTickMs, {} };
            flash.visual_only = true;                                   // hits nothing itself
            flash.friendly = true; flash.caster = actor->id; flash.skill = 0; flash.level = 1;
            flash.seed = d2d::rules::Rng{ fight.spawning.game.next() };   // FUN_0056ede0 -> FUN_0059fa30: a server missile's step
            fight.missiles.push_back(std::move(flash));
        }
        // FUN_00593710 ends on S->C 0x89 event 1 (FUN_00545760); each client's
        // 0x46aee0 dips its ambient, from missile cairnstones, in level 4.
        // Only with a StoneAlpha (object 17) in the rooms near the player's
        // (FUN_0065a620(room, 2, 0x11) at 0x46aefc).
        if (const auto stones = game_data->missiles.find("cairnstones"); stones != game_data->missiles.end())
            each_player([&](Player& player) {
                const auto rooms_near = near_rooms(*game_data, *level, player.player.x, player.player.y);
                if (std::ranges::none_of(level->npcs, [&](const Npc& stone) {
                        return stone.object_id == 17 && std::ranges::any_of(rooms_near, [&](const auto& room) { return room.first == level && room.second == stone.room; });
                    })) return;
                const auto frames = d2d::rules::cairn_dip(stones->second.param1, stones->second.range);
                player.events.push_back(ev::AmbientDip{ frames.fade_in, frames.hold, frames.back, d2d::rules::level_ids::kStonyField });
            });
        d2d::log::info("Search for Cain: the way to Tristram at ({:.1f}, {:.1f})", spot_x, spot_y);
    }

// The Den's monsters after a death (a1q1.cpp FUN_00590260): the last
// five are counted down in the quest log; the last one clears it, and a
// player who's earned the reward says so (event 0x23: the class's
// act1_complete_den, LAB_005900e0).
// Nothing till every Den room has populated (rules::DenQuest::killed);
// counted at each death (FUN_00590260), resent at log 4 with 6 or more.
auto World::den_count(std::uint32_t now_ms) -> void {
        if (level->id != d2d::rules::DenQuest::kDen || fight.mon_level != level) return;
        // The evil ones alone, counted since their making (FUN_00547d90): one turned to another side is off the count and
        // back on it as it turns again (FUN_00547dd0), its death on that side no death of the Den's (FUN_00547e50).
        const auto counts = [&](int type, int align) {
            return align == 0 && !(type >= 0 && std::size_t(type) < game_data->monsters.types.size() && game_data->monsters.types[std::size_t(type)].never_count);
        };
        const int left = int(std::ranges::count_if(fight.monsters, [&](const Monster& monster) { return monster.alive() && counts(monster.type, monster.align); }));
        // Each death in turn (FUN_00590260): its killer takes part, then the count with the ones dying after it
        // this frame still up.
        int dying = int(std::ranges::count_if(fight.kills, [&](const Fight::Kill& death) { return counts(death.type, death.align); }));
        for (const auto& death : fight.kills) {
            if (death.killer > 0) den.took_part(death.killer);
            if (counts(death.type, death.align)) --dying;
            const int remaining = left + dying;
            const auto kill = den.killed(remaining, every_room_populated(fight.spawning, *level));
            if (kill == d2d::rules::DenQuest::Kill::few) d2d::log::info("Den of Evil: {}", remaining == 1 ? "one monster left" : std::format("monsters remaining: {}", remaining));
            if (kill == d2d::rules::DenQuest::Kill::cleared) {
                d2d::log::info("Den of Evil: cleared");
                music_cue("music_quest_den");
                den_log_in = d2d::rules::quest_timer_steps(8);   // the log's "Return to Akara" 8 ticks on (0x5903d9 -> LAB_00590230)
                // FUN_00590260 at 0x590387..0x5903bd, as Blood Raven's (kill_credit):
                // the participants (FUN_005455f0); each player with bit 13 brings
                // their party in Act 1 (LAB_00590190 → FUN_00540510 → LAB_00590120;
                // local co-op is one party); the rest bit 14 (LAB_00590080); each
                // with bit 13 says the line (LAB_005900e0).
                using Den = d2d::rules::DenQuest;
                kill_credit(Den::kQuest, 0, { 13, 1 }, [&](const Player& player) { return den.participants.has(player.id); }, [&](Player&) { Den::credit(quests(), true); }, [&](Player&) { Den::credit(quests(), false); });
                each_player([&](Player&) { if (d2d::rules::quest::bit(quests(), Den::kQuest, 13)) class_cue("act1_complete_den", d2d::rules::quest_line_due(0x23, now_ms)); });   // unit event 0x23
            }
        }
        den_left = left;
    }

}  // namespace d2d::game
