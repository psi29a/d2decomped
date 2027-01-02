// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Search for Cain against game.exe's own functions (Quests/a1q4.cpp,
// tools/emu/quest_cain_steps.py): the join, the chain, the talk blocks, the
// balloons, the stones' order, and with three players in a World the Gibbet's
// credit and the rescue missed at Act 2's door. No game data.
//   test_quest_cain_steps CASES   d2d's answers, to diff with the oracle's
#include <act1/andariel.hpp>
#include <act1/burial_grounds.hpp>
#include <act1/cain.hpp>
#include <act1/chain.hpp>
#include <act1/den.hpp>
#include <act1/tools.hpp>
#include <act1/tower.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <quest.hpp>
#include <quest_case.hpp>
#include <quest_party.hpp>
#include <world.hpp>

#include <cstdint>
#include <cstdio>
#include <exception>
#include <span>
#include <stdexcept>
#include <string>

using namespace d2d::game;
using Cain = d2d::rules::CainQuest;
using d2d::test::Numbers;

namespace {
constexpr d2d::test::OracleCase kCases[] = {
#include "../quest_cain_steps_cases.inc"
};

Numbers gibbet(std::span<const int> fields, bool voice) {
    d2d::test::QuestParty party(Cain::kQuest, { fields[5], fields[8], fields[11] });
    auto& world = party.world;
    for (std::size_t index = 0; index < 3; ++index) party.set(index, fields[4 + 3 * index], fields[6 + 3 * index]);
    auto& cage = party.levels[0].npcs.emplace_back();
    cage.operate_fn = d2d::rules::operate_fn::kGibbet;
    party.levels[0].npcs.emplace_back().hc_idx = d2d::rules::monster_ids::kCain;
    if (fields[0]) world.operated[{ world.level, 0 }] = 1;
    world.cain.state = fields[1];
    world.cain.active = fields[2] != 0;
    world.cain.resolved = fields[3] != 0;
    world.cain_operate(0, 1000);
    const bool opened = world.cain_walk.npc >= 0;
    if (voice) return { !opened && party.players[0]->voice_until != 0 };
    Numbers out{ opened, world.cain.log };
    for (std::size_t index = 0; index < 3; ++index) out.push_back(party.word(index));
    return out;
}

Numbers rogues(std::span<const int> fields) {
    using namespace d2d::rules::level_ids;
    d2d::test::QuestParty party(Cain::kQuest, { kLutGholein, kLutGholein, kLutGholein });
    auto& world = party.world;
    for (std::size_t index = 0; index < 3; ++index) party.set(index, fields[3 + 2 * index], fields[4 + 2 * index]);
    world.cain.state = fields[0];
    world.cain.resolved = fields[1] != 0;
    world.cain.camp_cain = fields[2] != 0;
    Level from{};
    from.id = kTamoeHighland;
    world.act1_enter(from, party.levels[0]);
    const auto& cain = world.cain;
    Numbers out{ cain.state, cain.log, cain.resolved, cain.camp_due, cain.rescued_flag };
    for (std::size_t index = 0; index < 3; ++index) {
        out.push_back(party.word(index));
        out.push_back(cain.missed.has(party.players[index]->id));
    }
    return out;
}

// What everyone gets as the talk with Akara closes, or one goes into Tristram.
Numbers marks(const std::string& kind, std::span<const int> fields) {
    using namespace d2d::rules::level_ids;
    const bool closed = kind == "closed";
    const int first = closed ? kRogueEncampment : Cain::kTristram;
    d2d::test::QuestParty party(Cain::kQuest, { first, kRogueEncampment, kRogueEncampment });
    auto& world = party.world;
    for (std::size_t index = 0; index < 3; ++index) party.set(index, fields[3 + index], -1);
    Numbers out;
    if (closed) {
        world.cain.akara_log = fields[0] != 0;
        world.cain.decipher_log = fields[1] != 0;
        world.cain.state = fields[2];
        world.act1_talk_closed(Cain::kAkara);
    } else {
        world.cain.state = fields[0];
        world.cain.resolved = fields[1] != 0;
        world.cain.camp_cain = fields[2] != 0;
        Level from{};
        from.id = kStonyField;
        world.act1_enter(from, party.levels[0]);
        out.push_back(world.cain.state);
    }
    out.push_back(world.cain.log);
    for (std::size_t index = 0; index < 3; ++index) out.push_back(party.word(index));
    return out;
}

Numbers answer(const std::string& kind, std::span<const int> fields) {
    Cain cain;
    d2d::rules::QuestBits bits{};
    const auto want = [&](std::size_t count) { if (fields.size() != count) throw std::invalid_argument("a case of " + kind); };
    if (kind == "init") {
        Numbers out{ cain.state, cain.log };
        // The base is the state the log counts as over from: one with no part in it reads another line there.
        cain.log = 3;
        while (cain.log_state(bits) == 3) ++cain.state;
        out.push_back(cain.state);
        // The record its chain passes on to.
        d2d::rules::DenQuest den;
        d2d::rules::BurialQuest burial;
        d2d::rules::TowerQuest tower;
        d2d::rules::ToolsQuest tools;
        d2d::rules::AndyQuest andy;
        cain.active = false;
        d2d::rules::chain(Cain::kQuest, den, burial, cain, tower, tools, andy);
        out.push_back(tools.state == 1 ? d2d::rules::ToolsQuest::kQuest : 0);
        out.push_back(Cain::kQuest);
        return out;
    }
    if (kind == "block") { want(1); return d2d::test::block_row(Cain::kBlocks, fields[0]); }
    if (kind == "gibbet" || kind == "voice") { want(13); return gibbet(fields, kind == "voice"); }
    if (kind == "closed" || kind == "tristram") { want(6); return marks(kind, fields); }
    if (kind == "rogues") { want(9); return rogues(fields); }
    if (kind == "order") {
        want(2);
        auto low = std::uint32_t(fields[0]), high = std::uint32_t(fields[1]);
        cain.stone_order(low, high);
        Numbers out(cain.order.begin(), cain.order.end());
        out.push_back(low); out.push_back(high);
        return out;
    }
    if (kind == "chain") {
        want(2);
        cain.state = fields[0];
        cain.active = fields[1] != 0;
        const bool passed = cain.open();
        return { cain.state, passed };
    }
    if (kind == "join") {
        want(3);
        d2d::test::set_quest_word(bits, Cain::kQuest, fields[0]);
        cain.join(bits, fields[1] != 0, fields[2] != 0);
        return { cain.state, cain.log, cain.rejoined, cain.stones_open, cain.deciphered, cain.closed_join, cain.camp_due, cain.rescued_flag, cain.tree_used };
    }
    if (kind != "alert") throw std::invalid_argument("no such case: " + kind);
    want(6);
    d2d::test::set_quest_word(bits, Cain::kQuest, fields[0]);
    cain.state = fields[2];
    if (fields[4]) cain.missed.add(1);
    if (fields[5]) cain.thanked.add(1);
    return { cain.alert(bits, fields[1], fields[3] != 0, 1) };
}
}  // namespace

int main(int argc, char** argv) try {
    return d2d::test::run_oracle_cases(kCases, answer, argc, argv);
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
