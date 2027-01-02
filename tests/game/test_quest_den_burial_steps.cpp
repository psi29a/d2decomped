// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Den of Evil (a1q1) and Sisters' Burial Grounds (a1q2) against game.exe's
// own functions (tools/emu/quest_den_burial_steps.py): init, talk blocks,
// join, chain, talk, alert, said, talk_closed, level transitions (single and
// 3-player), Den clear and Blood Raven deaths (3-player levels/rooms, parties,
// game bits, voices), leave callbacks, and log send filters. No game data.
//   test_quest_den_burial_steps CASES   d2d's answers, to diff with the oracle's
#include <character.hpp>
#include <cues.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <quest_case.hpp>
#include <quest_party.hpp>
#include <quests.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <memory>
#include <span>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;
using Burial = d2d::rules::BurialQuest;
using Den = d2d::rules::DenQuest;
using d2d::test::Numbers;
namespace ids = d2d::rules::level_ids;

namespace {

constexpr d2d::test::OracleCase kCases[] = {
#include "../quest_den_burial_steps_cases.inc"
};

Numbers msg_row(const std::vector<d2d::rules::QuestMsg>& msgs) {
    Numbers out{ static_cast<long long>(msgs.size()) };
    for (const auto& msg : msgs) {
        out.push_back(msg.string);
        out.push_back(msg.greet ? 1 : 0);
    }
    return out;
}

Numbers den_init() {
    Den den;
    return { den.state, den.log, 4, Burial::kQuest, Den::kQuest, d2d::rules::kRespecQuest };
}

Numbers burial_init() {
    Burial burial;
    return { burial.state, burial.log, 4, 4, Burial::kQuest };
}

Numbers den_chain(int state, bool active) {
    d2d::test::QuestParty party(Den::kQuest, { ids::kRogueEncampment, ids::kRogueEncampment, ids::kRogueEncampment });
    auto& world = party.world;
    world.den.state = state;
    world.den.active = active;
    world.burial.open = true;
    world.burial.state = 0;
    world.chain(Den::kQuest);
    return { world.den.state, world.burial.state == 1 ? 1 : 0 };
}

Numbers burial_chain(int state, bool open) {
    Burial burial;
    burial.state = state;
    burial.open = open;
    const bool passed = burial.chain();
    return { burial.state, passed ? 1 : 0 };
}

Numbers den_said(std::span<const int> fields) {
    d2d::test::QuestParty party(Den::kQuest, { ids::kRogueEncampment, ids::kRogueEncampment, ids::kRogueEncampment });
    auto& world = party.world;
    world.den.state = fields[3];
    world.den.log = fields[4];
    world.den.active = fields[5] != 0;
    world.burial.open = true;
    world.burial.state = 0;
    d2d::test::set_quest_word(world.quests(), Den::kQuest, fields[2]);
    const auto before_pts = world.actor->character.stats.values[d2d::d2s::kSkillPts];
    world.act1_said(fields[0], fields[1]);
    const int skillpt = world.actor->character.stats.values[d2d::d2s::kSkillPts] > before_pts ? 1 : 0;
    return {
        world.den.state,
        world.den.log,
        world.den.told ? 1 : 0,
        skillpt,
        world.burial.state == 1 ? 1 : 0,
        d2d::test::quest_word(world.quests(), Den::kQuest),
        d2d::test::quest_word(world.quests(), d2d::rules::kRespecQuest),
        world.den.rewarded.has(world.actor->id) ? 1 : 0,
    };
}

Numbers burial_said(std::span<const int> fields) {
    d2d::test::QuestParty party(Burial::kQuest, { ids::kRogueEncampment, ids::kRogueEncampment, ids::kRogueEncampment });
    auto& world = party.world;
    world.burial.state = fields[3];
    world.burial.log = fields[4];
    world.burial.open = fields[5] != 0;
    world.cain.state = 0;
    world.cain.active = true;
    d2d::test::set_quest_word(world.quests(), Burial::kQuest, fields[2]);
    const int burial_was = world.burial.state;
    const bool hireling = world.burial.said(world.quests(), fields[0], fields[1], world.actor->id);
    const bool chained = hireling && burial_was != 5 && world.burial.state == 5;
    return {
        world.burial.state,
        world.burial.log,
        world.burial.pending ? 1 : 0,
        hireling ? 1 : 0,
        chained ? 1 : 0,
        d2d::test::quest_word(world.quests(), Burial::kQuest),
        world.burial.rewarded.has(world.actor->id) ? 1 : 0,
    };
}

Numbers burial_closed(std::span<const int> fields) {
    d2d::test::QuestParty party(Burial::kQuest, { ids::kRogueEncampment, ids::kRogueEncampment, ids::kRogueEncampment });
    auto& world = party.world;
    world.burial.pending = fields[1] != 0;
    world.burial.closing = fields[2] != 0;
    world.burial.log = fields[3];
    for (std::size_t idx = 0; idx < 3; ++idx) party.set(idx, fields[4 + idx], -1);
    world.act1_talk_closed(fields[0]);
    return {
        world.burial.log,
        world.burial.pending ? 1 : 0,
        world.burial.closing ? 1 : 0,
        world.burial.news ? 1 : 0,
        party.word(0),
        party.word(1),
        party.word(2),
    };
}

Numbers den_told(std::span<const int> fields) {
    d2d::test::QuestParty party(Den::kQuest, { ids::kRogueEncampment, ids::kRogueEncampment, ids::kRogueEncampment });
    for (std::size_t idx = 0; idx < 3; ++idx) party.set(idx, fields[idx], -1);
    party.world.den.active = true;
    party.world.den.state = 1;
    party.world.act1_said(Den::kAkara, 64);
    return { party.word(0), party.word(1), party.word(2) };
}

Numbers burial_told(std::span<const int> fields) {
    d2d::test::QuestParty party(Burial::kQuest, { ids::kRogueEncampment, ids::kRogueEncampment, ids::kRogueEncampment });
    for (std::size_t idx = 0; idx < 3; ++idx) party.set(idx, fields[idx], -1);
    party.world.burial.open = true;
    party.world.burial.state = 1;
    party.world.act1_said(Burial::kKashya, 81);
    return { party.word(0), party.word(1), party.word(2) };
}

Numbers den_crowd(std::span<const int> fields) {
    d2d::test::QuestParty party(Den::kQuest, { ids::kRogueEncampment, ids::kRogueEncampment, ids::kRogueEncampment });
    for (std::size_t idx = 0; idx < 3; ++idx) party.set(idx, fields[5 + idx], -1);
    party.world.den.state = fields[2];
    party.world.den.log = fields[3];
    party.world.den.active = fields[4] != 0;
    Level from_lvl{};
    Level into_lvl{};
    from_lvl.id = fields[0];
    into_lvl.id = fields[1];
    party.world.act1_enter(from_lvl, into_lvl);
    return { party.world.den.state, party.world.den.log, party.word(0), party.word(1), party.word(2) };
}

Numbers burial_crowd(std::span<const int> fields) {
    d2d::test::QuestParty party(Burial::kQuest, { ids::kRogueEncampment, ids::kRogueEncampment, ids::kRogueEncampment });
    for (std::size_t idx = 0; idx < 3; ++idx) party.set(idx, fields[5 + idx], -1);
    party.world.burial.state = fields[2];
    party.world.burial.log = fields[3];
    party.world.burial.open = fields[4] != 0;
    Level from_lvl{};
    Level into_lvl{};
    from_lvl.id = fields[0];
    into_lvl.id = fields[1];
    party.world.act1_enter(from_lvl, into_lvl);
    return { party.world.burial.state, party.world.burial.log, party.word(0), party.word(1), party.word(2) };
}

Numbers den_killed(std::span<const int> fields) {
    const bool is_open = fields[0] != 0;
    const int init_state = fields[1];
    const int init_log = fields[2];
    const int total = fields[3];
    const int dead = fields[4];
    const int populated = fields[5];
    const int total_rooms = fields[6];
    const int killer_idx = fields[7];
    if (total_rooms < 1 || total_rooms > 16 || populated < 0 || populated > total_rooms
        || total < 0 || total > 256 || dead < 0 || dead > total || killer_idx < -1 || killer_idx > 2) {
        throw std::invalid_argument("den_killed bounds");
    }

    d2d::test::TestData test;
    test.data.monsters.types.resize(std::max<std::size_t>(test.data.monsters.types.size(), 2));
    test.data.sound_index.emplace("amazon_act1_complete_den", 0x23);
    test.data.sound_index.emplace("music_quest_den", 0x123);
    Level den_lvl{};
    Level town_a1{};
    Level town_a2{};
    den_lvl.id = Den::kDen;
    town_a1.id = ids::kRogueEncampment;
    town_a2.id = ids::kLutGholein;
    den_lvl.ds1 = town_a1.ds1 = town_a2.ds1 = d2d::ds1::Map(8 * total_rooms, 8, 1, 1);
    for (int idx = 0; idx < total_rooms; ++idx) {
        den_lvl.rooms.push_back({ .x = 8 * idx, .y = 0, .width = 8, .height = 8 });
    }
    den_lvl.room_flags.assign(std::size_t(total_rooms), 0);
    den_lvl.nopop_rooms.assign(std::size_t(total_rooms), false);
    Character hero_char;
    hero_char.character_class = 0;
    hero_char.name = "Hero";
    World world(&test.data, -1, -1);
    world.level = &den_lvl;
    world.fight.enter(&den_lvl);
    world.loot.enter(&den_lvl);
    auto& spawn_lvl = world.fight.spawning.levels[&den_lvl];
    spawn_lvl.rooms_up.assign(std::size_t(total_rooms), false);
    for (int idx = 0; idx < populated; ++idx) spawn_lvl.rooms_up[std::size_t(idx)] = true;
    world.actor->character = hero_char;
    for (int idx = 1; idx < 3; ++idx) world.join(hero_char, true);
    world.split_levels = true;

    std::array<int, 3> player_ids{};
    std::array<int, 3> level_ids{};
    std::array<World::Player*, 3> heroes{};
    for (std::size_t idx = 0; idx < 3; ++idx) {
        auto& plr = *world.players[idx];
        const int word_val = fields[8 + 3 * idx];
        const int lvl_id = fields[9 + 3 * idx];
        const int party_id = fields[10 + 3 * idx];
        if (party_id < -1 || party_id > 100) throw std::invalid_argument("den_killed party_id");
        player_ids[idx] = plr.id;
        level_ids[idx] = lvl_id;
        heroes[idx] = &plr;
        plr.party = party_id < 0 ? -1 : party_id + 1;
        plr.on_level = lvl_id == Den::kDen ? &den_lvl : lvl_id == ids::kLutGholein ? &town_a2 : &town_a1;
        d2d::test::set_quest_word(plr.character.header.quests[0], Den::kQuest, word_val);
    }
    std::vector<decltype(world.players)::value_type> away;
    for (std::size_t idx = world.players.size(); idx-- > 0;) {
        if (level_ids[idx] != Den::kDen) {
            away.push_back(std::move(world.players[idx]));
            world.players.erase(world.players.begin() + std::ptrdiff_t(idx));
        }
    }
    for (const auto& plr : away) world.elsewhere.push_back(plr.get());

    world.den.active = is_open;
    world.den.state = init_state;
    world.den.log = init_log;
    world.cues.due.clear();
    const int remaining_alive = total - dead;
    for (int idx = 0; idx < remaining_alive; ++idx) {
        auto& mon = world.fight.monsters.emplace_back();
        mon.type = 0;
        mon.align = 0;
        mon.hit_points = 10;
    }
    const int killer_id = killer_idx >= 0 ? player_ids[std::size_t(killer_idx)] : 0;
    world.fight.kills.push_back({ .type = 0, .x = 3, .y = 3, .level = den_lvl.id, .super = 0, .id = -1, .killer = killer_id, .align = 0 });
    world.den_count(4000);
    int news_before_timer = 0;
    if (world.den.news) {
        world.each_in_game([&](World::Player&, int) {
            if (d2d::rules::quest_log_goes_to(world.quests(), Den::kQuest)) news_before_timer = 1;
        });
    }
    const int timer_fired = world.den_log_in > 0 ? 1 : 0;
    const int log_before_timer = world.den.log;
    while (world.den_log_in > 0) world.act1_quest_step();
    world.elsewhere.clear();
    for (auto& plr : away) world.players.push_back(std::move(plr));

    long long voice_mask = 0;
    for (std::size_t idx = 0; idx < 3; ++idx) {
        const bool spoke = std::ranges::any_of(world.cues.due, [&](const auto& cue) {
            return cue.unit == unit_key(kSoundOnPlayer, player_ids[idx])
                && cue.sound == test.data.sound_index.at("amazon_act1_complete_den");
        });
        if (spoke) voice_mask |= 1LL << idx;
    }
    const int game_bit13 = d2d::rules::quest::bit(world.game_bits, Den::kQuest, 13) ? 1 : 0;
    return {
        world.den.state,
        log_before_timer,
        world.den.closing ? 1 : 0,
        std::max(world.den_left, 0),
        timer_fired,
        world.den.log,
        game_bit13,
        d2d::test::quest_word(heroes[0]->character.header.quests[0], Den::kQuest),
        d2d::test::quest_word(heroes[1]->character.header.quests[0], Den::kQuest),
        d2d::test::quest_word(heroes[2]->character.header.quests[0], Den::kQuest),
        voice_mask,
        news_before_timer,
    };
}

Numbers burial_killed(std::span<const int> fields) {
    d2d::test::TestData test;
    test.data.monsters.types.resize(std::max<std::size_t>(test.data.monsters.types.size(), 2));
    test.data.sound_index.emplace("amazon_act1_complete_burial", 0x22);
    test.data.sound_index.emplace("music_quest_bloodraven", 0x122);
    Level lair{};
    Level rogue{};
    Level town_a2{};
    lair.id = Burial::kBurial;
    rogue.id = ids::kRogueEncampment;
    town_a2.id = ids::kLutGholein;
    lair.ds1 = rogue.ds1 = town_a2.ds1 = d2d::ds1::Map(48, 8, 1, 1);
    for (const int room_x : { 0, 8, 40 }) lair.rooms.push_back({ .x = room_x, .y = 0, .width = 8, .height = 8 });
    Character hero_char;
    hero_char.character_class = 0;
    hero_char.name = "Hero";
    World world(&test.data, -1, -1);
    world.level = &lair;
    world.fight.enter(&lair);
    world.loot.enter(&lair);
    world.actor->character = hero_char;
    for (int idx = 1; idx < 3; ++idx) world.join(hero_char, true);
    world.split_levels = true;

    std::array<int, 3> player_ids{};
    std::array<int, 3> positions{};
    std::array<World::Player*, 3> heroes{};
    constexpr std::array<float, 5> kSpotX{ 3, 3, 3, 11, 43 };
    for (std::size_t idx = 0; idx < 3; ++idx) {
        auto& plr = *world.players[idx];
        const int word_val = fields[2 + 3 * idx];
        const int pos = fields[3 + 3 * idx];
        const int party_id = fields[4 + 3 * idx];
        if (pos < 0 || pos > 4) throw std::invalid_argument("burial_killed pos");
        if (party_id < -1 || party_id > 100) throw std::invalid_argument("burial_killed party_id");
        player_ids[idx] = plr.id;
        positions[idx] = pos;
        heroes[idx] = &plr;
        plr.party = party_id < 0 ? -1 : party_id + 1;
        plr.on_level = pos == 0 ? &town_a2 : pos == 1 ? &rogue : &lair;
        plr.player.x = kSpotX[std::size_t(pos)];
        plr.player.y = 3;
        d2d::test::set_quest_word(plr.character.header.quests[0], Burial::kQuest, word_val);
    }
    std::vector<decltype(world.players)::value_type> away;
    for (std::size_t idx = world.players.size(); idx-- > 1;) {
        if (positions[idx] < 2) {
            away.push_back(std::move(world.players[idx]));
            world.players.erase(world.players.begin() + std::ptrdiff_t(idx));
        }
    }
    for (const auto& plr : away) world.elsewhere.push_back(plr.get());

    world.burial.open = fields[0] != 0;
    world.burial.state = 3;
    world.burial.log = fields[1];
    world.cues.due.clear();
    const Fight::Kill kill{ .type = 0, .x = 3, .y = 3, .level = lair.id, .super = 0, .id = -1, .killer = player_ids[0], .align = 0 };
    world.blood_raven_died(kill, 4000);
    const int timer_fired = world.burial.log_in > 0 ? 1 : 0;
    while (world.burial.log_in > 0) world.act1_quest_step();
    world.elsewhere.clear();
    for (auto& plr : away) world.players.push_back(std::move(plr));

    long long voice_mask = 0;
    for (std::size_t idx = 0; idx < 3; ++idx) {
        const bool spoke = std::ranges::any_of(world.cues.due, [&](const auto& cue) {
            return cue.unit == unit_key(kSoundOnPlayer, player_ids[idx])
                && cue.sound == test.data.sound_index.at("amazon_act1_complete_burial");
        });
        if (spoke) voice_mask |= 1LL << idx;
    }
    const int game_bit13 = d2d::rules::quest::bit(world.game_bits, Burial::kQuest, 13) ? 1 : 0;
    return {
        world.burial.state,
        world.burial.log,
        world.burial.closing ? 1 : 0,
        timer_fired,
        game_bit13,
        d2d::test::quest_word(heroes[0]->character.header.quests[0], Burial::kQuest),
        d2d::test::quest_word(heroes[1]->character.header.quests[0], Burial::kQuest),
        d2d::test::quest_word(heroes[2]->character.header.quests[0], Burial::kQuest),
        voice_mask,
    };
}

Numbers answer(const std::string& kind, std::span<const int> fields) {
    const auto want = [&](std::size_t count) {
        if (fields.size() != count) throw std::invalid_argument("a case of " + kind);
    };
    if (kind == "den_init") { want(0); return den_init(); }
    if (kind == "burial_init") { want(0); return burial_init(); }
    if (kind == "den_block") {
        want(1);
        if (fields[0] < 0 || fields[0] >= 5) throw std::invalid_argument("den_block index");
        return d2d::test::block_row(Den::kBlocks, fields[0]);
    }
    if (kind == "burial_block") {
        want(1);
        if (fields[0] < 0 || fields[0] >= 5) throw std::invalid_argument("burial_block index");
        return d2d::test::block_row(Burial::kBlocks, fields[0]);
    }
    if (kind == "den_chain") { want(2); return den_chain(fields[0], fields[1] != 0); }
    if (kind == "burial_chain") { want(2); return burial_chain(fields[0], fields[1] != 0); }
    if (kind == "den_said") { want(6); return den_said(fields); }
    if (kind == "burial_said") { want(6); return burial_said(fields); }
    if (kind == "burial_closed") { want(7); return burial_closed(fields); }
    if (kind == "den_told") { want(3); return den_told(fields); }
    if (kind == "burial_told") { want(3); return burial_told(fields); }
    if (kind == "den_crowd") { want(8); return den_crowd(fields); }
    if (kind == "burial_crowd") { want(8); return burial_crowd(fields); }
    if (kind == "den_killed") { want(17); return den_killed(fields); }
    if (kind == "burial_killed") { want(11); return burial_killed(fields); }

    Den den;
    Burial burial;
    d2d::rules::QuestBits bits{};
    if (kind == "den_join") {
        want(1);
        d2d::test::set_quest_word(bits, Den::kQuest, fields[0]);
        den.join(bits);
        return { den.state, den.log, den.active ? 1 : 0 };
    }
    if (kind == "burial_join") {
        want(1);
        d2d::test::set_quest_word(bits, Burial::kQuest, fields[0]);
        burial.join(bits);
        return { burial.state, burial.log, burial.open ? 1 : 0 };
    }
    if (kind == "den_talk") {
        want(5);
        d2d::test::set_quest_word(bits, Den::kQuest, fields[1]);
        den.state = fields[2];
        den.active = fields[3] != 0;
        if (fields[4] != 0) den.rewarded.add(1);
        return msg_row(den.talk(bits, fields[0], 1));
    }
    if (kind == "burial_talk") {
        want(5);
        d2d::test::set_quest_word(bits, Burial::kQuest, fields[1]);
        burial.state = fields[2];
        burial.open = fields[3] != 0;
        if (fields[4] != 0) burial.rewarded.add(1);
        return msg_row(burial.talk(bits, fields[0], 1));
    }
    if (kind == "den_alert") {
        want(4);
        d2d::test::set_quest_word(bits, Den::kQuest, fields[1]);
        den.state = fields[2];
        den.active = fields[3] != 0;
        return { den.alert(bits, fields[0]) ? 1 : 0 };
    }
    if (kind == "burial_alert") {
        want(4);
        d2d::test::set_quest_word(bits, Burial::kQuest, fields[1]);
        burial.state = fields[2];
        burial.open = fields[3] != 0;
        return { burial.alert(bits, fields[0]) ? 1 : 0 };
    }
    if (kind == "den_closed") {
        want(4);
        den.told = fields[1] != 0;
        den.closing = fields[2] != 0;
        den.log = fields[3];
        den.talk_closed(fields[0]);
        return { den.log, den.told ? 1 : 0, den.closing ? 1 : 0, den.news ? 1 : 0 };
    }
    if (kind == "den_level") {
        want(7);
        d2d::test::set_quest_word(bits, Den::kQuest, fields[2]);
        den.state = fields[3];
        den.log = fields[4];
        den.active = fields[5] != 0;
        if (fields[6] != 0) den.rewarded.add(1);
        if (fields[1] == Den::kDen) den.enter_den(bits);
        else if (fields[0] == ids::kRogueEncampment) den.left_town(bits, 1);
        return { den.state, den.log, den.closing ? 1 : 0, den.news ? 1 : 0, den.rewarded.has(1) ? 1 : 0,
                 d2d::test::quest_word(bits, Den::kQuest) };
    }
    if (kind == "burial_level") {
        want(7);
        d2d::test::set_quest_word(bits, Burial::kQuest, fields[2]);
        burial.state = fields[3];
        burial.log = fields[4];
        burial.open = fields[5] != 0;
        if (fields[6] != 0) burial.rewarded.add(1);
        burial.enter(bits, fields[0], fields[1], 1);
        return { burial.state, burial.log, burial.news ? 1 : 0, burial.rewarded.has(1) ? 1 : 0,
                 d2d::test::quest_word(bits, Burial::kQuest) };
    }
    if (kind == "den_left") {
        want(2);
        if (fields[0] != 0) den.participants.add(1);
        if (fields[1] != 0) den.rewarded.add(1);
        den.left(1);
        return { den.participants.has(1) ? 1 : 0, den.rewarded.has(1) ? 1 : 0 };
    }
    if (kind == "burial_left") {
        want(1);
        if (fields[0] != 0) burial.rewarded.add(1);
        burial.rewarded.remove(1);
        return { burial.rewarded.has(1) ? 1 : 0 };
    }
    if (kind == "den_log_filter") {
        want(1);
        d2d::test::set_quest_word(bits, Den::kQuest, fields[0]);
        return { d2d::rules::quest_log_goes_to(bits, Den::kQuest) ? 1 : 0 };
    }
    if (kind == "burial_log_filter") {
        want(1);
        d2d::test::set_quest_word(bits, Burial::kQuest, fields[0]);
        return { d2d::rules::quest_log_goes_to(bits, Burial::kQuest) ? 1 : 0 };
    }
    throw std::invalid_argument("an unknown case kind: " + kind);
}

}  // namespace

int main(int argc, char** argv) try {
    return d2d::test::run_oracle_cases(kCases, answer, argc, argv);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_den_burial_steps: %s\n", error.what());
    return 1;
}
