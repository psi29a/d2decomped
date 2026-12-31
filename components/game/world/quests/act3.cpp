// SPDX-License-Identifier: GPL-3.0-or-later
// Act 3's quests at the World's quest hooks (world.hpp: World::actN_*).
// A new act adds its own file like this one and a call at each hook.
#include "ai.hpp"
#include "fight.hpp"
#include "gamedata.hpp"
#include "level.hpp"
#include "log.hpp"
#include "npc.hpp"
#include "world.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <d2s_items.hpp>
#include <format>
#include <hire.hpp>
#include <iterator>
#include <monster_ids.hpp>
#include <object_ids.hpp>
#include <quests.hpp>
#include <quests_act3.hpp>
#include <rules.hpp>
#include <shrines.hpp>
#include <town_intros.hpp>
#include <tuple>
#include <uniques.hpp>
#include <utility>
#include <vector>

namespace d2d::game {

namespace {

// Lam Esen's downstream chain (FUN_005b7cd0 -> record 0x13, then 0x14): opens
// the Guardian once Lam Esen's Tome and the Blackened Temple are done or shut.
void chain_onward(World& world) {
    if ((world.lam_esen.open && world.lam_esen.state != 5) || (world.temple.open && world.temple.state != 7)) return;
    world.guardian.chain();
}

}  // namespace

auto World::act3_log(d2d::rules::QuestLogStates& log, const d2d::rules::QuestBits& bits) const -> void {
        log[d2d::rules::GoldenBirdQuest::kQuest] = std::uint8_t(golden_bird.log_state(bits, carries(d2d::rules::GoldenBirdQuest::kFigurine), carries(d2d::rules::GoldenBirdQuest::kBird), !fight.remote_monsters));
        log[d2d::rules::BladeQuest::kQuest] = std::uint8_t(blade.log_state(bits, carries(d2d::rules::BladeQuest::kGidbinn)));
        log[d2d::rules::KhalimQuest::kQuest] = std::uint8_t(khalim.log_state(bits, khalim_parts(), temple.orb_broken));
        log[d2d::rules::BlackenedTempleQuest::kQuest] = std::uint8_t(temple.log_state(bits));
        log[d2d::rules::GuardianQuest::kQuest] = std::uint8_t(guardian.log_state(bits));
        const bool party_tome = std::ranges::any_of(players, [&](const auto& player) { return same_party(*actor, *player) && carries(*player, d2d::rules::LamEsenQuest::kTome); })
            || std::ranges::any_of(elsewhere, [&](const auto* player) { return same_party(*actor, *player) && carries(*player, d2d::rules::LamEsenQuest::kTome); });
        log[d2d::rules::LamEsenQuest::kQuest] = std::uint8_t(lam_esen.log_state(bits, carries("bbb"), !fight.remote_monsters, d2d::rules::level_act(level->id) == 2, party_tome));
    }

// The player joins: each act 3 record's +0xd4 (FUN_005b7c10, LAB_005b8470, FUN_005b9700, FUN_005ba870, LAB_005bb480, LAB_005bcc80).
auto World::act3_join() -> void {
        fight.spawning.orb_smashed = d2d::rules::quest::bit(quests(), 0x12, 0);   // a3q5's join (FUN_005bb480): Khalim's Will done
        // a3q7's join (LAB_005bd2c0): seen him (word 0x20 bit 0): the game's bit 13 (FUN_00544720) and no Dark Wanderer.
        fight.spawning.wanderer_seen = d2d::rules::quest::bit(quests(), 0x20, 0);
        if (fight.spawning.wanderer_seen) d2d::rules::quest::set(game_bits, 0x20, 13);
        d2d::rules::HratliGreeting::join(quests(), game_bits);
        lam_esen = {};
        lam_esen.join(quests(), game_bits, carries(d2d::rules::LamEsenQuest::kTome), actor->id);
        khalim = {};
        khalim.join(quests(), khalim_parts());
        temple = {};
        temple.join(quests(), game_bits);
        guardian = {};
        guardian.join(quests(), game_bits);
        bridge_check = 0;
        blade = {};
        blade.open = !closed_at_join[std::size_t(d2d::rules::BladeQuest::kQuest)];   // FUN_00544410: +9 cleared
        blade.join(quests(), carries(d2d::rules::BladeQuest::kGidbinn));
        actor->had_gidbinn = carries(d2d::rules::BladeQuest::kGidbinn); gidbinn_in = 0; gidbinn_due = false; gidbinn_altar = -1; gidbinn_level = nullptr;
        ormus_walk = {}; ormus_at = nullptr; stand_on = {};
        golden_bird = {};
        // A save's corpse loads before the joins (0x53458b): its figurine or bird's
        // event 4 reaches the new record first (World::item_event).
        for (const auto& corpse : actor->corpses)
            for (const auto& item : corpse.items)
                if (item.code == d2d::rules::GoldenBirdQuest::kFigurine || item.code == d2d::rules::GoldenBirdQuest::kBird) item_event(item.code, now, true);
        golden_bird.join(quests(), carries(d2d::rules::GoldenBirdQuest::kBird), carries(d2d::rules::GoldenBirdQuest::kFigurine));
        // The corpse's pickups send (FUN_005ba6a0, flag 1); whether the joiner is on the game's list then isn't traced.
        golden_bird.news = false;
    }

// A level change: a3q5's and a3q6's states past the docks go by Lam Esen's game bit 13 (FUN_00544760(game,
// 0x11, 0xd) at 0x5bb1ce and 0x5bc45e), not their own.
auto World::act3_enter(const Level& from, const Level& into) -> void {
        const bool tome_done = d2d::rules::quest::bit(game_bits, d2d::rules::LamEsenQuest::kQuest, 13);
        if (lam_esen.enter(quests(), from.id, into.id, actor->id))   // 0x5b76ca: every player's bits
            each_in_game([&](Player&, int) { lam_esen.told(quests()); });
        if (guardian.enter(quests(), from.id, into.id, tome_done)) each_in_game([&](Player&, int) { guardian.mark(quests()); });
        khalim.enter(into.id);
        if (temple.enter(quests(), from.id, into.id, tome_done)) each_in_game([&](Player&, int) { temple.mark(quests()); });
        blade.enter(quests(), from.id, into.id, carries(d2d::rules::BladeQuest::kGidbinn));
    }

auto World::act3_talk(std::vector<d2d::rules::QuestMsg>& out, int hc_idx) -> void {
        std::ranges::copy(d2d::rules::HratliGreeting::talk(quests(), hc_idx, actor->character.header.cls), std::back_inserter(out));
        std::ranges::copy(lam_esen.talk(quests(), hc_idx, carries(d2d::rules::LamEsenQuest::kTome), actor->id), std::back_inserter(out));
        std::ranges::copy(khalim.talk(quests(), hc_idx, khalim_parts(), !temple.orb_broken), std::back_inserter(out));
        std::ranges::copy(temple.talk(quests(), hc_idx, actor->id), std::back_inserter(out));
        std::ranges::copy(guardian.talk(quests(), hc_idx, actor->id), std::back_inserter(out));
        std::ranges::copy(blade.talk(quests(), hc_idx, carries(d2d::rules::BladeQuest::kGidbinn), actor->id), std::back_inserter(out));
        std::ranges::copy(golden_bird.talk(quests(), hc_idx, carries(d2d::rules::GoldenBirdQuest::kFigurine), carries(d2d::rules::GoldenBirdQuest::kBird), actor->id), std::back_inserter(out));
    }

// A talk with `hc_idx` closed: each act 3 record's +0xa8 (LAB_005b8c50, LAB_005b8020, LAB_005ba0b0, LAB_005bb0c0,
// LAB_005bc370).
auto World::act3_talk_closed(int hc_idx) -> void {
        blade.talk_closed(quests(), hc_idx, carries(d2d::rules::BladeQuest::kGidbinn));
        khalim.talk_closed(hc_idx);
        golden_bird.talk_closed(hc_idx);
        if (temple.talk_closed(hc_idx)) each_in_game([&](Player&, int) { temple.mark(quests()); });   // LAB_005badc0 over the players
        guardian.talk_closed(hc_idx);
    }

// The player heard `message_string` from `hc_idx`: each act 3 record's +0xcc (FUN_005b7740 .. FUN_005bc5a0).
auto World::act3_said(int hc_idx, int message_string) -> void {
        d2d::rules::HratliGreeting::said(quests(), game_bits, hc_idx, message_string);
        // Lam Esen's Tome handed to Alkor (FUN_005b7740): the tome goes (FUN_00544160), 5 stat points.
        const auto heard = lam_esen.said(quests(), game_bits, hc_idx, message_string, carries(d2d::rules::LamEsenQuest::kTome), d2d::rules::level_act(level->id) == 2, actor->id);
        if (heard.told_all) each_in_game([&](Player&, int) { lam_esen.told(quests()); });   // 0x5b77cb: every player's bits
        if (heard.stat_points) class_cue("act3_complete_lamesen", now);
        if (heard.takes_tome) take_carried(d2d::rules::LamEsenQuest::kTome);   // taken (FUN_00544160): no drop event
        if (heard.stat_points) actor->character.stats.values[d2d::d2s::kStatPts] += heard.stat_points;
        if (heard.takes_tome || heard.stat_points) d2d::log::info("Lam Esen's Tome: handed to Alkor, +{} stat points", heard.stat_points);
        if (heard.first) {
            const int giver = actor->id;
            each_in_game([&](Player& player, int their_act) {
                if (player.id == giver) return;
                const int points = d2d::rules::LamEsenQuest::hand_in_credit(quests(), their_act == 2);
                if (points) { player.character.stats.values[d2d::d2s::kStatPts] += points; class_cue("act3_complete_lamesen", now); }
            });
        }
        if (heard.chain) chain_onward(*this);
        // The Golden Bird (FUN_005ba320): the figurine for the bird at Meshif's, the bird to Alkor, his potion.
        using Bird = d2d::rules::GoldenBirdQuest;
        const auto bird = golden_bird.said(quests(), game_bits, hc_idx, message_string, carries(Bird::kFigurine), carries(Bird::kBird), actor->id);
        if (bird.takes_figurine) take_carried(Bird::kFigurine);
        if (bird.gives_bird) { give_item(Bird::kBird, now); d2d::log::info("The Golden Bird: Meshif's golden bird"); }
        if (bird.takes_bird) take_carried(Bird::kBird);
        // 0x5ba2f0: the stage's bit to the talker's party.
        if (bird.party_bit != 0) {
            const Player& talker = *actor;
            each_in_game([&](Player& player, int) { if (&player != &talker && same_party(player, talker)) Bird::party_heard(quests(), bird.party_bit); });
        }
        if (bird.gives_potion) act3_chain();
        if (bird.gives_potion) { give_item(Bird::kPotion, now); d2d::log::info("The Golden Bird: Alkor's Potion of Life"); }
        // Khalim's Will (FUN_005b8060): Cain's bits; the Blackened Temple
        // (FUN_005bb210): Cain's done, Khalim's parts gone once his Will's done.
        khalim.said(quests(), hc_idx, message_string);
        // Ormus's told states go by Lam Esen's game bit 13 (word 0x11: 0x5bc603, 0x5bb26f).
        const bool tome_done = d2d::rules::quest::bit(game_bits, d2d::rules::LamEsenQuest::kQuest, 13);
        guardian.said(quests(), hc_idx, message_string, tome_done);
        if (temple.said(quests(), game_bits, hc_idx, message_string, tome_done, actor->id)) {
            using K = d2d::rules::KhalimQuest;
            for (const char* part : { K::kEyeCode, K::kHeartCode, K::kBrainCode, K::kFlailCode, K::kWillCode }) while (carries(part)) take_carried(part);
            d2d::log::info("The Blackened Temple: done, Khalim's parts taken");
        }
        // The Blade of the Old Religion (FUN_005b9240): Ormus takes the Gidbinn, his rare ring; Asheara's free mercenary (FUN_00579180).
        using Blade = d2d::rules::BladeQuest;
        const auto blade_heard = blade.said(quests(), game_bits, hc_idx, message_string, carries(Blade::kGidbinn), actor->id);
        if (blade_heard.takes_gidbinn) {
            class_cue("act3_complete_blade", now);   // FUN_005b9520: unit event 0x41
            take_carried(Blade::kGidbinn);
            const Player& giver = *actor;          // the party's share (local co-op: everyone's the party)
            each_player([&](Player& player) { if (&player != &giver && same_party(player, giver)) Blade::party_credit(quests(), d2d::rules::level_act(level->id) == 2); });
            each_in_game([&](Player&, int) { Blade::missed(quests(), carries(Blade::kGidbinn)); });
            d2d::log::info("The Blade of the Old Religion: the Gidbinn to Ormus");
        }
        if (blade_heard.ring) {
            give_item(Blade::kRing, now, Blade::kRingLevel[std::size_t(std::clamp(actor->character.header.active_difficulty(), 0, 2))], 6);
            d2d::log::info("The Blade of the Old Religion: Ormus's ring");
        }
        // None with a mercenary already (the expansion: a dead one too), as Kashya's (World::kashya_merc).
        const auto& header = actor->character.header;
        const bool has_merc = header.merc_seed && (actor->character.expansion || !header.merc_dead);
        if (blade_heard.merc && !has_merc) {
            // FUN_00579180: the first one for hire, free, the list rolled anew.
            auto offers = hire_offers(act());
            if (!offers.empty()) {
                auto free_offer = offers.front();
                free_offer.cost = 0;
                d2d::rules::hire(free_offer, actor->character.header, actor->character.stats);
                for (auto& entry : hire_lists[std::size_t(act())]) if (d2d::rules::for_hire(entry)) { entry.hired = true; break; }
                hire_list(act());
                spawn_merc();
                d2d::log::info("The Blade of the Old Religion: Asheara's free mercenary");
            }
        }
    }

// The Golden Bird's +0xf0 (FUN_005ba7b0): Khalim's Will and the Blade. One done or shut hands it on to Lam Esen's Tome,
// that to the Blackened Temple, that to the Guardian (record +0x10: 0xf, FUN_005b7cd0; 0x13, FUN_005bb410; 0x14).
auto World::act3_chain() -> void {
        if (!khalim.chain()) chain_onward(*this);
        if (!blade.chain()) chain_onward(*this);
    }

auto World::act3_alert(int hc_idx) -> bool {
        return d2d::rules::TownIntros::alert(quests(), town_intros(), hc_idx)
            || d2d::rules::HratliGreeting::alert(quests(), hc_idx)
            || lam_esen.alert(quests(), hc_idx, carries(d2d::rules::LamEsenQuest::kTome))
            || khalim.alert(quests(), hc_idx, khalim_parts(), !temple.orb_broken)
            || temple.alert(quests(), hc_idx)
            || guardian.alert(quests(), hc_idx)
            || blade.alert(quests(), hc_idx, carries(d2d::rules::BladeQuest::kGidbinn))
            || d2d::rules::GoldenBirdQuest::alert(quests(), hc_idx, carries(d2d::rules::GoldenBirdQuest::kFigurine), carries(d2d::rules::GoldenBirdQuest::kBird));
    }

auto World::act3_kill(const Fight::Kill& kill, std::uint32_t now_ms) -> void {
        if (kill.type == d2d::rules::monster_ids::kMephisto && !hosted_quests) mephisto_died(kill, now_ms);
        if (!hosted_quests && std::ranges::contains(d2d::rules::BlackenedTempleQuest::kCouncil, kill.super)) {   // FUN_005bbc00
            using K = d2d::rules::KhalimQuest;
            using Temple = d2d::rules::BlackenedTempleQuest;
            // Until both rounds are done each death recounts who needs what, over every player in the game by
            // the act of their own level (LAB_005bb7b0, the walk's callback pushed at 0x5bbc5c), wherever they stand.
            if (!temple.flail_dropped || !temple.cube_dropped) {
                int flails = 0, cubes = 0;
                each_in_game([&](Player&, int act) {
                    flails += Temple::wants_flail(act == 2, d2d::rules::quest::bit(quests(), K::kQuest, 0), carries(K::kFlailCode) || carries(K::kWillCode));
                    cubes += Temple::wants_cube(act == 2, carries(Temple::kCube));
                });
                temple.count_needs(flails, cubes);
            }
            const auto death = temple.council_died(game_bits);
            int landed = 0;
            for (int copy = 0; copy < death.flails; ++copy) landed += loot.put({ .code = K::kFlailCode }, kill.x, kill.y, kill.level, fight.spawning.game, now_ms);
            if (death.flail_round) temple.flail_dropped = landed > 0;   // 0x5bbcad..0x5bbcc9: only landed flails count; the Cube drop's result is ignored (0x5bbd23)
            for (int copy = 0; copy < death.cubes; ++copy) loot.put({ .code = Temple::kCube }, kill.x, kill.y, kill.level, fight.spawning.game, now_ms);
            // The last death's share, every player in the game (FUN_005bae20: in act 3 by the last Councillor's body);
            // then each with bit 13 brings their party in act 3 (LAB_005bb6c0, LAB_005bb640); then bit 14 to the rest
            // (LAB_005bb710) and their line, unit event 0x40, to each with bit 13 (LAB_005bb770).
            if (death.last) {   // only with the record open (council_died)
                const auto share = [&](bool by_him) {
                    static_cast<void>(Temple::council_credit(quests(), by_him, d2d::rules::quest::bit(quests(), K::kQuest, 0)));   // the bits say who
                };
                const auto took_part = [&] { return d2d::rules::quest::bit(quests(), Temple::kQuest, 13); };
                each_in_game([&](Player& player, int their_act) {
                    if (their_act == 2 && level_of(player) == level && near_room(kill.x, kill.y, player.player.x, player.player.y)) share(true);
                });
                std::vector<int> credited;
                each_in_game([&](Player& player, int) { if (player.party >= 0 && took_part()) credited.push_back(player.party); });
                each_in_game([&](Player& player, int their_act) { if (their_act == 2 && std::ranges::contains(credited, player.party)) share(true); });
                each_in_game([&](Player&, int) {
                    share(false);
                    if (took_part()) class_cue("act3_complete_blackened", now_ms);
                });
            }
            if (death.last) d2d::log::info("The Blackened Temple: the Council is dead");
        }
        if (!hosted_quests && blade.killed(kill.id)) {   // FUN_005b9980: the guardian drops the Gidbinn
            loot.put({ .code = d2d::rules::BladeQuest::kGidbinn }, kill.x, kill.y, kill.level, fight.spawning.game, now_ms);
            each_in_game([&](Player&, int) { blade.mark(quests(), carries(d2d::rules::BladeQuest::kGidbinn)); });   // everyone (FUN_005b8b20)
            d2d::log::info("The Blade of the Old Religion: the Gidbinn drops");
        }
        if (!hosted_quests && golden_bird.killed(quests(), kill.id)) {   // FUN_005bab60: its carrier drops the jade figurine
            // It lands where Loot::put finds room: a neighbour level's room when the carrier stood in one.
            const auto landing = loot.find_landing(kill.x, kill.y);
            loot.put({ .code = d2d::rules::GoldenBirdQuest::kFigurine }, kill.x, kill.y, kill.level, fight.spawning.game, now_ms);
            d2d::log::info("The Golden Bird: the jade figurine drops on level {}", landing && landing->level ? landing->level->id : level->id);
        }
    }

// FUN_005a09e0 calls FUN_00544e80 when a qualifying boss is made,
// including one in a nearby room before the player enters that level.
// Drained once a tick (after rooms_up) and on arrival, in creation order:
// the same first boss as game.exe's bind at the make, which disarms it.
// A Council superunique made under level 0x6c (FUN_005a49b0's case 0x1a,
// 0x1b, 0x1d -> FUN_00545b50 -> FUN_005bb550) goes to the Blackened Temple.
auto World::act3_bind_new_bosses() -> void {
        auto made = std::exchange(fight.made_bosses, {});
        if (hosted_quests) return;
        const auto super_of = [&](int unit_id) {
            for (const auto& monster : fight.monsters) if (monster.id == unit_id) return monster.super;
            for (const auto& [kept_level, monsters] : fight.kept)
                for (const auto& monster : monsters) if (monster.id == unit_id) return monster.super;
            return -1;
        };
        const bool tome_done = d2d::rules::quest::bit(game_bits, d2d::rules::LamEsenQuest::kQuest, 13);   // 0x5bb5fb
        for (const auto& boss : made) {
            if (boss.level < 0x6c && std::ranges::contains(d2d::rules::BlackenedTempleQuest::kCouncil, super_of(boss.id))
                && temple.council_made_one(boss.id, tome_done))
                each_in_game([&](Player&, int) { temple.mark(quests()); });
            if (golden_bird.armed && d2d::rules::level_act(boss.level) == 2 && boss.type != 0x197 && !game_data->mon_is_npc[std::size_t(boss.type)])
                golden_bird.made(boss.id);
        }
    }

// A quest-clock step: a3q3's timer (7 ticks, FUN_005b9a30) and a3q7's
// afterglow (2 ticks, FUN_005bd390) and a3q6's log after Mephisto (12
// ticks, 0x5bc720) run.
auto World::act3_quest_step() -> void {
        if (gidbinn_in > 0 && --gidbinn_in == 0) gidbinn_due = true;
        if (afterglow_in > 0 && --afterglow_in == 0) afterglow_due = true;
        guardian.quest_step();
    }

// Ormus and the Gidbinn stand (a3q3). His talk's close after he took the
// Gidbinn sets data +6 (0x5b8cb1); his think (FUN_005e7130, class 0xff ->
// FUN_005b9ca0) walks him to the stand's spot, which its InitFn 39
// (FUN_005b9d40) kept at +0x10 / +0x14 (rules::npc_think's quest_spot), and
// there runs FUN_005b9cd0: +6 cleared; the stand (its id at +0x28) to mode 1,
// its event 1 at FrameCnt1 + 1 frames on (objects.bin +0xdc >> 8, 0x5b9d0b),
// data +0x2c 2. The event (FUN_00581490): still in mode 1, with Mode2, mode 2.
// The walk and the arrival belong to the stand's level: the arrival is taken
// on that level's turn (a level change between his think and this keeps it),
// and another level's turn leaves the walk be.
auto World::gidbinn_stand(std::uint32_t now_ms) -> void {
        const auto stand = std::ranges::find(level->npcs, d2d::rules::object_ids::kGidbinnStand, &Npc::object_id);
        const int index = int(stand - level->npcs.begin());
        if (ormus_at == level) {
            ormus_at = nullptr;
            if (blade.to_stand) {
                blade.at_stand(stand != level->npcs.end());
                if (stand != level->npcs.end()) {
                    set_door_mode(index, 1, now_ms);
                    stand_on = { level, index, now_ms + std::uint32_t(stand->op_frames + 1) * kTickMs };
                    d2d::log::info("The Blade of the Old Religion: Ormus puts the Gidbinn on its stand");
                }
            }
        }
        if (!blade.to_stand || hosted_quests) ormus_walk = {};
        else if (stand != level->npcs.end()) ormus_walk = { level, int(std::floor(stand->x * 5)), int(std::floor(stand->y * 5)) };
        if (stand_on.level != level || now_ms < stand_on.due || std::size_t(stand_on.npc) >= level->npcs.size()) return;
        const auto state = doors.find({ level, stand_on.npc });
        if (state != doors.end() && state->second.mode == 1 && level->npcs[std::size_t(stand_on.npc)].mode2) set_door_mode(stand_on.npc, 2, stand_on.due);
        stand_on = {};
    }

// The act's per-tick work: the Guardian's chain, the bridge, a3q3's guardians and its pickup; then a log moved
// with flag 1 (FUN_00544300) is sent (S->C 0x5d) to each player its record's callback passes (rules::quest_log_goes_to:
// FUN_005b7340, FUN_005b8bf0, FUN_005b9e70, FUN_005baf70, FUN_005bc210), for act 3's records but a3q2's.
auto World::act3_update(std::uint32_t now_ms) -> void {
        if (d2d::rules::quest::bit(quests(), d2d::rules::BlackenedTempleQuest::kQuest, 0)) guardian.chain();   // a3q5's +0xf0
        mephisto_bridge(now_ms);
        gidbinn_stand(now_ms);
        // a3q3's timer (FUN_005b9a30): with a player in a room near the altar's
        // (FUN_00619da0 at its spot, its near list FUN_00619790), a unique
        // fetish (fetish11) and its pack come (FUN_005b9930 -> FUN_005a43e0).
        // One look: every path returns 1, so with no player there they
        // never come (#394). It's taken on the altar's level's turn (split
        // levels: the quest step runs on the first turn), and World::tick
        // drops it at the tick's end if that level had no turn.
        if (gidbinn_due && level == gidbinn_level && std::exchange(gidbinn_due, false) && !blade.spawned && gidbinn_altar >= 0 && std::size_t(gidbinn_altar) < level->npcs.size()) {
            const auto& altar = level->npcs[std::size_t(gidbinn_altar)];
            const auto rooms = near_rooms(*game_data, *level, altar.x, altar.y);
            const bool by_altar = std::ranges::any_of(players, [&](const auto& player) {
                return std::ranges::contains(rooms, std::pair{ level, room_of(*level, player->player.x, player->player.y) });
            });
            if (by_altar && d2d::rules::BladeQuest::kGuardian < int(game_data->monsters.types.size())) {
                const int diff = actor->character.header.active_difficulty();
                // FUN_005b9930 -> FUN_005a43e0 makes the guardian as the room fill makes any boss (objgroups.cpp): the unit's look and
                // variant and one roll for its life on its seed, then FUN_005a0760 with the champion flag set (5b9930 pushes 1): a
                // champion with one champion mod and no pack, else a unique with its mods and FUN_005a2120's pack of rand(4) + 3
                // (FUN_005a0c00 with min 3, max 6), each fetish taking the leader's mods' inits (FUN_0058f380).
                auto fetish_lord = make_monster(*game_data, d2d::rules::BladeQuest::kGuardian, altar.x + 1, altar.y + 1, fight.rng, diff, false, fight.game_players(), level->id, d2d::rules::Rng{ fight.spawning.game.next() }, fight.spawning.region(level->id));
                d2d::rules::Rng own = fetish_lord.seed;
                own.next();
                const auto rolled = d2d::rules::roll_boss(game_data->umods, game_data->monsters.types[std::size_t(d2d::rules::BladeQuest::kGuardian)], diff, true, own, false);
                const bool champion = rolled.kind == d2d::rules::Boss::champion;
                const int minion = game_data->monsters.types[std::size_t(d2d::rules::BladeQuest::kGuardian)].minion[0];
                const int party = champion ? 0 : own(4) + 3;
                make_boss(*game_data, fetish_lord, rolled.kind, rolled.mods, -1, champion ? rolled.name_seed : int(own.next() & 0xffff), diff, fetish_lord.seed, fight.game_players());
                finish_unit_seed(*game_data, fetish_lord);
                const int leader = fight.add_monster(std::move(fetish_lord));
                blade.spawned = true; blade.guardian = fight.monsters.back().id;
                for (int i = 0; minion >= 0 && i < party; ++i) {
                    auto fetish = make_monster(*game_data, minion, altar.x + float(i % 3) - 1, altar.y + float(i / 3), fight.rng, diff, false, fight.game_players(), level->id, d2d::rules::Rng{ fight.spawning.game.next() }, fight.spawning.region(level->id));
                    make_boss(*game_data, fetish, d2d::rules::Boss::minion, rolled.mods, -1, 0, diff, fetish.seed, fight.game_players());   // the leader's mods' inits (FUN_0058f380)
                    finish_unit_seed(*game_data, fetish);
                    fetish.leader = leader;                               // its pack's lord (FUN_005a43e0's group)
                    fight.add_monster(std::move(fetish));
                }
                d2d::log::info("The Blade of the Old Religion: the guardians come");
            }
        }
        if (const bool gidbinn = carries(d2d::rules::BladeQuest::kGidbinn); !hosted_quests) {
            if (gidbinn && !actor->had_gidbinn && blade.picked_up(quests())) d2d::log::info("The Blade of the Old Religion: the Gidbinn (FUN_00553380)");
            actor->had_gidbinn = gidbinn;
        }
        const std::tuple<int, bool*, const int*> records[] = { { d2d::rules::LamEsenQuest::kQuest, &lam_esen.news, &lam_esen.log }, { d2d::rules::BladeQuest::kQuest, &blade.news, &blade.log },
                                                  { d2d::rules::GoldenBirdQuest::kQuest, &golden_bird.news, &golden_bird.log }, { d2d::rules::BlackenedTempleQuest::kQuest, &temple.news, &temple.log },
                                                  { d2d::rules::GuardianQuest::kQuest, &guardian.news, &guardian.log }, { d2d::rules::KhalimQuest::kQuest, &khalim.news, &khalim.log } };
        for (const auto& [quest, news, log] : records) {
            if (!std::exchange(*news, false)) continue;
            for (auto& player : players) {
                const auto difficulty = std::size_t(std::clamp(player->character.header.active_difficulty(), 0, 2));
                if (d2d::rules::quest_log_goes_to(player->character.header.quests[difficulty], quest)) player->events.push_back(ev::QuestNews{ quest, *log });
            }
        }
    }

}  // namespace d2d::game
