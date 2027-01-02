// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Act 5 opening (a5q0) and Siege on Harrogath (a5q1) against game.exe's own
// functions (tools/emu/quest_siege_steps.py): intro talks, alerts, said, join,
// chain, talk, alert, log, said, talk_closed, Shenk seen, level changes
// (single and 3-player), and Shenk's death (3-player rooms, parties, voices).
// No game data.
//   test_quest_siege_steps CASES   d2d's answers, to diff with the oracle's
#include <act1/chain.hpp>
#include <act5/opening.hpp>
#include <act5/rescue.hpp>
#include <act5/siege.hpp>
#include <character.hpp>
#include <cues.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <quest.hpp>
#include <quest_case.hpp>
#include <quest_party.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>
#include <span>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;
using Opening = d2d::rules::Act5Opening;
using Siege = d2d::rules::SiegeQuest;
using d2d::test::Numbers;
namespace ids = d2d::rules::level_ids;

namespace {

constexpr d2d::test::OracleCase kCases[] = {
#include "../quest_siege_steps_cases.inc"
};

Numbers msg_row(const std::vector<d2d::rules::QuestMsg>& msgs) {
    Numbers out{ static_cast<long long>(msgs.size()) };
    for (const auto& msg : msgs) {
        out.push_back(msg.string);
        out.push_back(msg.greet ? 1 : 0);
    }
    return out;
}

Numbers init() {
    Siege siege;
    Numbers out{ siege.state, siege.log };
    d2d::rules::QuestBits rewarded{};
    d2d::rules::quest::set(rewarded, Siege::kQuest, 1);
    d2d::rules::quest::set(rewarded, Siege::kQuest, 5);
    out.push_back(siege.log_state(rewarded));
    d2d::test::QuestParty party(Siege::kQuest, { ids::kHarrogath, ids::kHarrogath, ids::kHarrogath });
    auto& world = party.world;
    world.siege.open = false;
    world.act5_chain();
    out.push_back(world.rescue.state == 1 ? d2d::rules::RescueQuest::kQuest - 4 : 0);
    out.push_back(Siege::kQuest);
    out.push_back(0x2a);
    out.push_back(0);
    return out;
}

Numbers chain(int state, bool is_open) {
    d2d::test::QuestParty party(Siege::kQuest, { ids::kHarrogath, ids::kHarrogath, ids::kHarrogath });
    auto& world = party.world;
    world.siege.state = state;
    world.siege.open = is_open;
    world.rescue.open = true;
    world.rescue.state = 0;
    world.act5_chain();
    return { world.siege.state, world.rescue.state == 1 ? 1 : 0 };
}

Numbers told(std::span<const int> fields) {
    d2d::test::QuestParty party(Siege::kQuest, { ids::kHarrogath, ids::kHarrogath, ids::kHarrogath });
    for (std::size_t idx = 0; idx < 3; ++idx) party.set(idx, fields[idx], -1);
    party.world.siege.open = true;
    party.world.siege.state = 1;
    party.world.act5_said(Siege::kLarzuk, Siege::kTold);
    return { party.word(0), party.word(1), party.word(2) };
}

Numbers crowd(std::span<const int> fields) {
    d2d::test::QuestParty party(Siege::kQuest, { ids::kHarrogath, ids::kHarrogath, ids::kHarrogath });
    for (std::size_t idx = 0; idx < 3; ++idx) party.set(idx, fields[4 + idx], -1);
    party.world.siege.open = true;
    party.world.siege.state = fields[2];
    party.world.siege.log = fields[3];
    Level from_lvl{};
    Level into_lvl{};
    from_lvl.id = fields[0];
    into_lvl.id = fields[1];
    party.world.act5_enter(from_lvl, into_lvl);
    return { party.world.siege.state, party.world.siege.log, party.word(0), party.word(1), party.word(2) };
}

Numbers shenk_death(std::span<const int> fields) {
    d2d::test::TestData test;
    auto& types = test.data.monsters.types;
    types.resize(std::max<std::size_t>(types.size(), 0x230));
    test.data.mon_bin.resize(0x2c6);
    for (const std::size_t uber : { std::size_t{ 0x2c0 }, std::size_t{ 0x2c1 }, std::size_t{ 0x2c5 } }) test.data.mon_bin[uber] = uber;
    types[0x1f].base = 0x1f;
    test.data.mon_bin[0x1f] = 0x1f;
    test.data.sound_index.emplace("amazon_act5_defeat_overseer", 0x50);
    test.data.sound_index.emplace("music_quest_shenk", 0x150);
    Level lair{};
    Level rogue{};
    Level harrogath{};
    lair.id = ids::kBloodyFoothills;
    rogue.id = ids::kRogueEncampment;
    harrogath.id = ids::kHarrogath;
    lair.ds1 = rogue.ds1 = harrogath.ds1 = d2d::ds1::Map(48, 8, 1, 1);
    for (const int room_x : { 0, 8, 40 }) lair.rooms.push_back({ .x = room_x, .y = 0, .width = 8, .height = 8 });
    Character hero_char;
    hero_char.character_class = 0;
    hero_char.name = "Loner";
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
        player_ids[idx] = plr.id;
        positions[idx] = pos;
        heroes[idx] = &plr;
        plr.party = party_id < 0 ? -1 : party_id + 1;
        plr.on_level = pos == 0 ? &rogue : pos == 1 ? &harrogath : &lair;
        plr.player.x = kSpotX[std::size_t(pos)];
        plr.player.y = 3;
        d2d::test::set_quest_word(plr.character.header.quests[0], Siege::kQuest, word_val);
    }
    std::vector<decltype(world.players)::value_type> away;
    for (std::size_t idx = world.players.size(); idx-- > 1;) {
        if (positions[idx] < 2) {
            away.push_back(std::move(world.players[idx]));
            world.players.erase(world.players.begin() + std::ptrdiff_t(idx));
        }
    }
    for (const auto& plr : away) world.elsewhere.push_back(plr.get());
    world.siege.open = fields[0] != 0;
    world.siege.log = fields[1];
    world.cues.due.clear();
    const Fight::Kill kill{ 0x1f, 3, 3, lair.id, Siege::kShenk, 900, player_ids[0] };
    world.act5_kill(kill, 4000);
    world.elsewhere.clear();
    long long voice_mask = 0;
    for (std::size_t idx = 0; idx < 3; ++idx) {
        const bool spoke = std::ranges::any_of(world.cues.due, [&](const auto& cue) {
            return cue.unit == unit_key(kSoundOnPlayer, player_ids[idx])
                && cue.sound == test.data.sound_index.at("amazon_act5_defeat_overseer");
        });
        if (spoke) voice_mask |= 1LL << idx;
    }
    return {
        world.siege.log,
        d2d::test::quest_word(heroes[0]->character.header.quests[0], Siege::kQuest),
        d2d::test::quest_word(heroes[1]->character.header.quests[0], Siege::kQuest),
        d2d::test::quest_word(heroes[2]->character.header.quests[0], Siege::kQuest),
        voice_mask,
    };
}

Numbers answer(const std::string& kind, std::span<const int> fields) {
    const auto want = [&](std::size_t count) {
        if (fields.size() != count) throw std::invalid_argument("a case of " + kind);
    };
    if (kind == "init") { want(0); return init(); }
    if (kind == "intro_block") { want(1); return d2d::test::block_row(Opening::kBlocks, fields[0]); }
    if (kind == "block") { want(1); return d2d::test::block_row(Siege::kBlocks, fields[0]); }
    if (kind == "intro_talk") {
        want(3);
        return msg_row(Opening::talk(std::uint64_t(fields[2]) << 30, fields[0], fields[1]));
    }
    if (kind == "intro_alert") {
        want(2);
        return { Opening::alert(std::uint64_t(fields[1]) << 30, fields[0]) ? 1 : 0 };
    }
    if (kind == "intro_said") {
        want(5);
        std::uint64_t intros = std::uint64_t(fields[2]) << 30;
        Siege siege;
        siege.state = fields[3];
        siege.open = fields[4] != 0;
        if (Opening::said(intros, fields[0], fields[1])) siege.malah_heard();
        return { static_cast<long long>((intros >> 30) & 0x1F), siege.state };
    }
    if (kind == "chain") { want(2); return chain(fields[0], fields[1] != 0); }
    if (kind == "told") { want(3); return told(fields); }
    if (kind == "crowd") { want(7); return crowd(fields); }
    if (kind == "shenk") { want(11); return shenk_death(fields); }

    Siege siege;
    d2d::rules::QuestBits bits{};
    if (kind == "join") {
        want(2);
        d2d::test::set_quest_word(bits, Siege::kQuest, fields[0]);
        siege.join(bits, fields[1] != 0);
        return { siege.state, siege.log, siege.open ? 1 : 0 };
    }
    if (kind == "talk") {
        want(4);
        d2d::test::set_quest_word(bits, Siege::kQuest, fields[1]);
        siege.state = fields[2];
        siege.open = fields[3] != 0;
        return msg_row(siege.talk(bits, fields[0]));
    }
    if (kind == "alert") {
        want(4);
        d2d::test::set_quest_word(bits, Siege::kQuest, fields[1]);
        siege.state = fields[2];
        siege.open = fields[3] != 0;
        return { siege.alert(bits, fields[0]) ? 1 : 0 };
    }
    if (kind == "log") {
        want(4);
        d2d::test::set_quest_word(bits, Siege::kQuest, fields[0]);
        siege.state = fields[1];
        siege.log = fields[2];
        siege.open = fields[3] != 0;
        return { siege.log_state(bits) };
    }
    if (kind == "said") {
        want(6);
        d2d::test::set_quest_word(bits, Siege::kQuest, fields[2]);
        siege.state = fields[3];
        siege.log = fields[4];
        siege.open = fields[5] != 0;
        const bool chained = siege.said(bits, fields[0], fields[1]);
        return { siege.state, siege.log, siege.told_heard ? 1 : 0, siege.reward_heard ? 1 : 0, chained ? 1 : 0,
                 d2d::test::quest_word(bits, Siege::kQuest) };
    }
    if (kind == "closed") {
        want(4);
        siege.told_heard = fields[1] != 0;
        siege.reward_heard = fields[2] != 0;
        siege.log = fields[3];
        siege.talk_closed(fields[0]);
        return { siege.log, siege.told_heard ? 1 : 0, siege.reward_heard ? 1 : 0, siege.news ? 1 : 0 };
    }
    if (kind == "shenk_seen") {
        want(3);
        siege.open = fields[0] != 0;
        siege.log = fields[1];
        if (fields[2] == Siege::kShenk) siege.shenk_seen();
        return { siege.log, siege.news ? 1 : 0 };
    }
    if (kind == "level") {
        want(6);
        d2d::test::set_quest_word(bits, Siege::kQuest, fields[2]);
        siege.state = fields[3];
        siege.log = fields[4];
        siege.open = fields[5] != 0;
        siege.enter(bits, fields[0], fields[1]);
        return { siege.state, siege.log, d2d::test::quest_word(bits, Siege::kQuest) };
    }
    throw std::invalid_argument("an unknown case kind: " + kind);
}

}  // namespace

int main(int argc, char** argv) try {
    return d2d::test::run_oracle_cases(kCases, answer, argc, argv);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_siege_steps: %s\n", error.what());
    return 1;
}
