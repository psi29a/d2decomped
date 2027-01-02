// SPDX-License-Identifier: GPL-3.0-or-later
// Act 1's quests at the World's quest hooks (world.hpp: World::actN_*).
// A new act adds its own file like this one and a call at each hook.
#include "fight.hpp"
#include "gamedata.hpp"
#include "level.hpp"
#include "log.hpp"
#include "world.hpp"
#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <d2s_items.hpp>
#include <format>
#include <item_gen.hpp>
#include <iterator>
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <object_ids.hpp>
#include <quests.hpp>
#include <quests_act5.hpp>
#include <string_view>
#include <town_intros.hpp>
#include <tuple>
#include <utility>
#include <vector>

namespace d2d::game {

// Each act's quests at the World's quest hooks (world/quests/actN.cpp),
// called act by act; a new act adds its file and a call at each hook.
// The quest log's states (World::view).
auto World::act1_log(d2d::rules::QuestLogStates& log, const d2d::rules::QuestBits& bits) const -> void {
        const int clvl = int(actor->character.stats.get(d2d::d2s::kLevel));
        log = { 0, std::uint8_t(den.log_state(bits)), std::uint8_t(burial.log_state(bits)),
                std::uint8_t(tools.log_state(bits, malus_party(), clvl)), std::uint8_t(cain.log_state(bits)),
                std::uint8_t(tower.log_state(bits)), std::uint8_t(andy.log_state(bits)) };
    }

// A new game's join (FUN_00546270): each record's join, the chains.
auto World::act1_join() -> void {
        cow_portal_opened = false;
        den = {};
        den.join(quests());
        andy = {};
        andy.join(quests());
        burial = {};
        burial.join(quests());
        tower = {};
        tower.join(quests());
        tools = {};
        tools.join(quests(), carries("hdm"));
        cain = {};
        cain.join(quests(), carries("bks"), carries("bkd"));
        chain(1);
        if (cain.camp_spawn()) place_camp_cain();
        camp_cain_state();                                           // the join keeps the current level's states
    }

// The rescue is over (FUN_00596ca0 with its second argument, FUN_005928c0 over
// the monsters): Tristram's Cain, while he is out (walking to his portal),
// goes unless anyone is listed on him. Listed, his talkers are reset
// (FUN_00573180) and he stays, the departure left undone (+0x61 stays clear).
// Each talker also gets FUN_00592880's 0x5d: their client can't click him
// (LAB_004a2c70). Kept so, he sleeps with Tristram's room and wakes with it as
// any monster does (Levels SaveMonsters 1, MonStats2 restore 1: FUN_005431f0 ->
// FUN_005421a0, back by FUN_005424f0); d2d's npc_states hold him meanwhile.
auto World::cain_leaves_tristram() -> void {
        const Level* tristram = game_data->level(d2d::rules::CainQuest::kTristram);
        if (!tristram) return;
        for (std::size_t i = 0; i < tristram->npcs.size(); ++i) {
            if (tristram->npcs[i].hc_idx != d2d::rules::monster_ids::kCain) continue;
            if (clear_talkers(tristram->id, int(i), true) || cain_walk.npc != int(i)) continue;
            cain_walk.npc = -1;                                                  // FUN_005a7e60 / FUN_005a7c20: removed, +0x61 set
            if (level == tristram && i < npc_states.size()) npc_states[i].hidden = true;
        }
    }

// The player went from level `from` to this one: each record's level-change hook (+0xac).
auto World::act1_enter(const Level& from, const Level& into) -> void {
        if (into.id == d2d::rules::DenQuest::kDen) {
            if (den.enter_den(quests())) each_in_game([&](Player&, int) { den.mark(quests()); });   // FUN_00590470
        } else if (from.id == d2d::rules::level_ids::kRogueEncampment) {
            const int den_log_was = den.log;
            if (den.left_town(quests(), actor->id)) {   // FUN_00590470: marks all players before setting log 1 (0x590576)
                const int den_log_now = den.log;
                den.log = den_log_was;
                each_in_game([&](Player&, int) { den.mark(quests()); });
                den.log = den_log_now;
            }
        }
        if (andy.enter(quests(), from.id, into.id, actor->id)) each_in_game([&](Player&, int) { andy.mark(quests()); });   // FUN_00596010
        if (burial.enter(quests(), from.id, into.id, actor->id)) each_in_game([&](Player&, int) { burial.mark(quests()); });   // FUN_00590fa0
        if (tower.enter(quests(), from.id, into.id, actor->id)) each_in_game([&](Player&, int) { tower.mark(quests()); });
        if (tools.enter(quests(), from.id)) each_in_game([&](Player&, int) { tools.mark(quests()); });   // LAB_00591810
        const int cain_was = cain.state;
        const bool cain_open = cain.state != 7;
        if (cain.enter(quests(), from.id, into.id, actor->id)) place_camp_cain();   // FUN_00596de0: into the camp, at the start object
        if (cain_was > 5 && cain.state == 5) each_in_game([&](Player&, int) { cain.mark(quests()); });   // into Tristram, not freed yet (0x596e6a)
        if (cain_open && cain.state == 7) cain_leaves_tristram();   // FUN_00596ca0(0, 1): FUN_005928c0 over the monsters
        if (cain_open && cain.state == 7) each_in_game([&](Player& player, int) { cain.missed_it(quests(), player.id); });   // FUN_00592b10 over the players
    }

// As each object is made (its room up): the Moldy Tome's InitFn 4 (FUN_00595a00) with
// its record closed at the join (+9 clear) puts it in mode 3, not selectable; the malus
// stand's InitFn 15 (FUN_00544950) with its record off, mode 2; cellar 5's
// chests' InitFn 47 (FUN_00595a50) lists each (up to 8) for the Countess's
// treasure, then FUN_005954f0. Tyrael's portal to Harrogath (InitFn 78,
// FUN_005b5840), Baal's portals (75, FUN_0058e670) and the last portal (77,
// FUN_0058e710) take their record's mode: the game's first mode 1, later ones 2
// (both Selectable; mode 0 isn't); the client's OP counter takes mode 1 to 2 (slime_doors_on).
// The Gidbinn stand's InitFn 39 (FUN_005b9d40) takes a3q3's data +0x2c: 2 once
// Ormus has it (BladeQuest::stand_done), else 0; the Gidbinn's altar's InitFn 25
// (0x5b9af7) mode 2 with a3q3 shut (+9 clear: closed_at_join). Act 5's preset red
// portals (InitFn 12, FUN_0054fe70) open their pairs (red_portal_made).
auto World::init_new_objects() -> void {
        auto& seen = objects_inited[level];
        for (; seen < level->npcs.size(); ++seen) {
            const auto& made = level->npcs[seen];
            if (level->id == d2d::rules::TowerQuest::kCellar && made.root == "objects" && made.object_id == d2d::rules::object_ids::kLargeChestR
                && tower.chests.size() < 8 && !std::ranges::contains(tower.chests, int(seen))) {
                tower.chests.push_back(int(seen));
                tower_treasure_made();
            }
            const int operate_fn = made.operate_fn;
            if (operate_fn == d2d::rules::operate_fn::kMoldyTome && closed_at_join[std::size_t(d2d::rules::TowerQuest::kQuest)])
                doors.try_emplace({ level, int(seen) }, Door{ 3, now });
            if (operate_fn == d2d::rules::ToolsQuest::kStand && !tools.active) doors.try_emplace({ level, int(seen) }, Door{ 2, now });
            if (made.root != "objects") continue;
            // The sewers' stairs (InitFn 41, FUN_005b8660): mode 2 with a3q2 closed (+9) or its stairs open (data +8);
            // the Durance's (53, FUN_005bbb70): 2 with the orb broken (a3q5 data +0xc).
            // 0x5b85e0, 0x5b86b0: opened (1, then 2), or 2 with the quest shut.
            if ((operate_fn == d2d::rules::operate_fn::kSewerStairs && (!khalim.open || khalim.stairs_open))
                || (operate_fn == d2d::rules::operate_fn::kDuranceStairs && temple.orb_broken))
                doors.try_emplace({ level, int(seen) }, Door{ 2, now });
            if (made.object_id == d2d::rules::object_ids::kArcaneSpikes || made.object_id == d2d::rules::object_ids::kTombSpikes)
                object_events.push_back({ level, int(seen), now + 25 * kTickMs });   // InitFn 24 (0x54fb90)
            if (made.object_id == d2d::rules::object_ids::kLastPortal)
                doors.try_emplace({ level, int(seen) }, Door{ std::exchange(last_portal_made, true) ? 2 : 1, now });
            if (made.object_id == d2d::rules::object_ids::kGidbinnStand && blade.stand_done) doors.try_emplace({ level, int(seen) }, Door{ 2, now });
            if (operate_fn == d2d::rules::operate_fn::kGidbinnAltar && !blade.open) doors.try_emplace({ level, int(seen) }, Door{ 2, now });
            if (made.object_id == d2d::rules::EveQuest::kChamberPortal || made.object_id == d2d::rules::EveQuest::kThronePortal)
                doors.try_emplace({ level, int(seen) }, Door{ std::exchange(eve.chamber_portal_mode, 2), now });
            if (made.object_id == d2d::rules::EveQuest::kLastPortal)
                doors.try_emplace({ level, int(seen) }, Door{ std::exchange(eve.last_portal_mode, 2), now });
            if (made.object_id == d2d::rules::object_ids::kPermanentPortal && d2d::rules::object_ids::red_portal_destination(level->id))
                static_cast<void>(red_portal_made(seen, now));   // false: it stays an object leading nowhere, logged
        }
    }

auto World::act1_talk(std::vector<d2d::rules::QuestMsg>& out, int hc_idx, bool fresh) -> void {
        if (hc_idx == d2d::rules::monster_ids::kFlavie) {
            // Flavie's chat (FUN_00596a90: the talk hook FUN_00596c40 puts on
            // quest records 7 and 25, so a talk runs it twice, each a roll on the
            // player's seed; the second's line is the one left): with the Den not
            // cleared in this game and the player's not done (bits 0, 13, 1),
            // "Turn back" / "Halt" (rand 2), else a "Beware" (rand 3 + 2).
            // Block n of the record's table (0x738778) is message 59 + n for
            // Flavie, and the client's speech box (FUN_004a10e0) shows message m
            // as string m: RogueSignpostGossip1..5.
            namespace quest = d2d::rules::quest;
            // 0x596bc0: Flavie's test.
            const bool warn = !quest::bit(game_bits, 1, 13) && den.active && !quest::bit(quests(), 1, 0) && !quest::bit(quests(), 1, 13) && !quest::bit(quests(), 1, 1);
            if (fresh)
                for (int run = 0; run < 2; ++run) flavie_line = 59 + d2d::rules::flavie_block(warn, actor->seed);
            out.push_back({ flavie_line, true });
        }
        std::ranges::copy(den.talk(quests(), hc_idx, actor->id), std::back_inserter(out));
        std::ranges::copy(andy.talk(quests(), hc_idx, actor->id), std::back_inserter(out));
        std::ranges::copy(burial.talk(quests(), hc_idx, actor->id), std::back_inserter(out));
        std::ranges::copy(tower.talk(quests(), hc_idx, actor->id), std::back_inserter(out));
        std::ranges::copy(tools.talk(quests(), hc_idx, holding_malus(), int(actor->character.stats.get(d2d::d2s::kLevel))), std::back_inserter(out));
        if (const auto bkd = std::ranges::find(actor->character.items, std::string_view("bkd"), &d2d::d2s::Item::code);
            fresh && act() == 0 && cain.stones_done && bkd != actor->character.items.end()) actor->character.items.erase(bkd);   // FUN_00592580
        std::ranges::copy(cain.talk(quests(), hc_idx, carries("bks"), actor->id), std::back_inserter(out));
    }

// A talk with `hc_idx` closed: each record's +0xa8 hook.
auto World::act1_talk_closed(int hc_idx) -> void {
        den.talk_closed(hc_idx);
        andy.talk_closed(hc_idx);
        if (burial.talk_closed(quests(), hc_idx)) each_in_game([&](Player&, int) { burial.mark(quests()); });
        tools.talk_closed(quests(), hc_idx);
        if (cain.talk_closed(quests(), hc_idx)) each_in_game([&](Player&, int) { cain.mark(quests()); });
    }

// A quest message heard from `hc_idx`: each record's +0xcc hook.
auto World::act1_said(int hc_idx, int message_string) -> void {
        if (tower.said(quests(), hc_idx, message_string, actor->id)) { d2d::log::info("The Forgotten Tower: done"); chain(5); }   // FUN_00594960
        if (andy.said(quests(), hc_idx, message_string, actor->id)) {
            d2d::log::info("Sisters to the Slaughter: done, Warriv's caravan goes east");
        }
        if (hc_idx == d2d::rules::AndyQuest::kCain && message_string == 166)   // FUN_00595c60: every player marked (LAB_00595bd0)
            each_in_game([&](Player&, int) { andy.mark(quests()); });
        const int tools_was = tools.state;
        if (tools.said(quests(), hc_idx, message_string, holding_malus())) {   // FUN_00544160: the malus goes
            class_cue("act1_complete_tools", now);   // Charsi's completion voice, unit event 0x24
            const Player& returner = *actor;         // the party's share (local co-op: everyone's the party)
            each_player([&](Player& player) {
                if (&player != &returner && same_party(player, returner)) d2d::rules::ToolsQuest::party_credit(quests(), int(player.character.stats.get(d2d::d2s::kLevel)));
            });
            if (tools_was == 4 && tools.state == 5) chain(3);   // FUN_00591490: its own +0xf0
            else if (tools.active && tools.carried_in) andy.chain();   // data+0xa1: quest 6's +0xf0
            take_carried("hdm");
            d2d::log::info("Tools of the Trade: the malus is back, Charsi's imbue is due");
        }
        using Said = d2d::rules::CainQuest::Said;
        const auto scroll = std::ranges::find(actor->character.items, std::string_view("bks"), &d2d::d2s::Item::code);
        const bool cain_flagged = cain.rescued_flag;
        const d2d::rules::CainQuest cain_before = cain;   // a copy on purpose: a ring that finds no floor is never made: the claim below is put back
        const auto bits_before = quests();
        const auto cain_said = cain.said(quests(), hc_idx, message_string, scroll != actor->character.items.end(), actor->id);
        if (cain_said == Said::decipher) {        // the scroll goes (FUN_00544160), a new bkd (FUN_005466b0): into the inventory, else at the feet
            take_carried("bks");
            give_item("bkd", now, d2d::rules::player_ilvl(int(actor->character.stats.get(d2d::d2s::kLevel))));
            d2d::log::info("Search for Cain: Akara deciphered the scroll");
        }
        if (cain_said == Said::ring) {            // FUN_005466b0: into the inventory, else at the feet
            static constexpr int kIlvl[3] = { 7, 30, 60 };
            const int diff = std::clamp(actor->character.header.active_difficulty(), 0, 2);
            // A put that finds no floor makes no item (FUN_00555da0 returns 0): nothing to take, cue or log.
            if (loot.put({ .code = "rin", .quality = diff ? 6 : 4 }, actor->player.x, actor->player.y, kIlvl[diff], fight.spawning.game, now)) {
                loot.take(loot.ground.size() - 1, now);
                cues.cue("item_ring", now, actor->player.x, actor->player.y);   // FUN_005458e0(4): S->C 0x5d flags 2, the client's item_ring (FUN_004a2cb0)
                d2d::log::info("Search for Cain: done, Akara's ring");
                if (!cain_flagged && d2d::rules::quest::bit(quests(), 4, 13)) chain(4);   // FUN_00592250: the game's (4, 13) goes on
            } else {
                // d2d's choice (not traced): no ring means no reward, so the claim (bits, rewarded, state) stays open for a retry.
                cain = cain_before;
                quests() = bits_before;
            }
        }
        const int den_was = den.state, burial_was = burial.state;
        if (den.said(quests(), hc_idx, message_string, actor->id)) {
            ++actor->character.stats.values[d2d::d2s::kSkillPts];
            d2d::log::info("Den of Evil: Akara's reward, a skill point");
            if (den_was != 5 && den.state == 5) chain(1);   // FUN_0058fdd0
        }
        if (hc_idx == d2d::rules::DenQuest::kAkara && message_string == 64)
            each_in_game([&](Player&, int) { den.mark(quests()); });   // FUN_0058fdd0 (0x58fe3f)
        if (burial.said(quests(), hc_idx, message_string, actor->id)) {
            kashya_merc();
            if (burial_was != 5 && burial.state == 5) chain(2);   // FUN_00590980
        }
        if (hc_idx == d2d::rules::BurialQuest::kKashya && message_string == 81)
            each_in_game([&](Player&, int) { burial.mark(quests()); });   // FUN_00590980 (0x5909ec)
    }

auto World::act1_tick() -> void {
        if (tristram_due.level && now >= tristram_due.born) {      // FUN_005a9930
            portal[2] = std::exchange(tristram_due, {});
            cues.cue("object_townportal", now, portal[2].x, portal[2].y);
        }
        tower_treasure(day_at);
    }

// A quest step: act 1's timers (Andariel's, Blood Raven's, the Tower's, the Den's log 5 and the stones' portal).
auto World::act1_quest_step() -> void {
        if (andy.tick())                                    // her timer's 10 (FUN_00596490): each player in level 0x25, a town portal at them
            each_in_game([&](Player& player, int) { if (level_of(player)->id == d2d::rules::level_ids::kCatacombsLevel4) player.portal_due = true; });
        burial.tick();
        tower.tick();
        if (den_log_in > 0 && --den_log_in == 0 && den.state == 4) { den.log = 5; den.news = true; }   // LAB_00590230: "Return to Akara" (flag 1), only still cleared (0x590232)
        if (stones_portal_in > 0 && --stones_portal_in == 0) stones_portal();      // 0x59366e -> FUN_00592d50
    }

// A log moved with flag 1 (FUN_00544300): sent (S->C 0x5d) to each player its record's callback passes
// (rules::quest_log_goes_to: each player's own bits, not the lead's alone), for each of act 1's six records.
auto World::act1_update() -> void {
        const std::tuple<int, bool*, const int*> records[] = { { d2d::rules::DenQuest::kQuest, &den.news, &den.log }, { d2d::rules::BurialQuest::kQuest, &burial.news, &burial.log },
                                                  { d2d::rules::ToolsQuest::kQuest, &tools.news, &tools.log }, { d2d::rules::CainQuest::kQuest, &cain.news, &cain.log },
                                                  { d2d::rules::TowerQuest::kQuest, &tower.news, &tower.log }, { d2d::rules::AndyQuest::kQuest, &andy.news, &andy.log } };
        for (const auto& [quest, news, log] : records) {
            if (!std::exchange(*news, false)) continue;
            for (auto& player : players) {
                const auto difficulty = std::size_t(std::clamp(player->character.header.active_difficulty(), 0, 2));
                if (d2d::rules::quest_log_goes_to(player->character.header.quests[difficulty], quest)) player->events.push_back(ev::QuestNews{ quest, *log });
            }
        }
    }

auto World::act1_alert(int hc_idx) -> bool {
        return d2d::rules::TownIntros::alert(quests(), town_intros(), hc_idx)
            || den.alert(quests(), hc_idx)
            || andy.alert(quests(), hc_idx, actor->id)
            || burial.alert(quests(), hc_idx)
            || tower.alert(quests(), hc_idx, actor->id)
            || tools.alert(quests(), hc_idx, holding_malus(), int(actor->character.stats.get(d2d::d2s::kLevel)))
            || cain.alert(quests(), hc_idx, carries("bks"), actor->id);
    }

auto World::act1_kill(const Fight::Kill& kill, std::uint32_t now_ms) -> void {
        if (kill.type == d2d::rules::monster_ids::kAndariel) {
            // The client death effect is independent of quest reward eligibility.
            each_player([](Player& player) { player.events.push_back(ev::QuestQuake{}); });
            andariel_died(kill, now_ms);
        }   // a pet's kill too, the player dead
        if (kill.type == d2d::rules::monster_ids::kBloodRaven) blood_raven_died(kill, now_ms);
        if (kill.super == d2d::rules::TowerQuest::kCountess) countess_died(now_ms);
        if (kill.super == d2d::rules::CainQuest::kCowKing) cow_king_died(kill, now_ms);
    }

// The Cow King (FUN_00593e70, bound to a1q4): for a killer with the game won here and bit 10 clear, bit 10 for them
// and for everyone on the farm, which closes the portal to them (cow_portal_opens), and 8 stamina potions. With no
// player to thank the farm gets the bit and the potions all the same.
auto World::cow_king_died(const Fight::Kill& kill, std::uint32_t now_ms) -> void {
        if (hosted_quests) return;
        bool first = true;
        each_in_game([&](Player& player, int) {
            if (player.id == kill.killer) first = d2d::rules::CainQuest::cow_king_slain(quests(), actor->character.expansion);
        });
        if (!first) return;
        each_player([&](Player&) { d2d::rules::quest::set(quests(), d2d::rules::CainQuest::kQuest, d2d::rules::CainQuest::kCowKingBit); });   // LAB_00593e30
        for (int potion = 0; potion < 8; ++potion) loot.put({ .code = "vps" }, kill.x, kill.y, kill.level, fight.spawning.game, now_ms);
        d2d::log::info("the Cow King is dead");
    }

}  // namespace d2d::game
