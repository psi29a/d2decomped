// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What Act 1's quests do to the record and three players in a World, against
// game.exe's own functions (Quests/a1q3.cpp .. a1q6.cpp,
// tools/emu/quest_act1_events.py): FUN_00591490, FUN_00594960, FUN_00595c60
// (heard), FUN_00595010, FUN_00596010 (level change), LAB_00591810, FUN_00591ed0 (join),
// FUN_00591ac0 (the malus stand), FUN_00591960, FUN_00591790, FUN_00594e70
// (the Moldy Tome) and FUN_00592580's spare scroll. No game data.
//   test_quest_act1_events CASES   d2d's answers, to diff with the oracle's
#include <act1/andariel.hpp>
#include <act1/cain.hpp>
#include <act1/tools.hpp>
#include <act1/tower.hpp>
#include <d2s_items.hpp>
#include <level.hpp>
#include <monster_ids.hpp>
#include <object_ids.hpp>
#include <protocol.hpp>
#include <quest.hpp>
#include <quest_case.hpp>
#include <quest_party.hpp>
#include <world.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

using namespace d2d::game;
namespace rules = d2d::rules;
using d2d::test::Numbers;
using d2d::test::QuestParty;

namespace {
constexpr d2d::test::OracleCase kCases[] = {
#include "../quest_act1_events_cases.inc"
};

// The three players' quest words, onto the answer.
void words(Numbers& out, QuestParty& party) {
    for (std::size_t index = 0; index < 3; ++index) out.push_back(party.word(index));
}
// Give the three players their quest words, in no party.
void set_words(QuestParty& party, std::span<const int> values) {
    for (std::size_t index = 0; index < 3; ++index) party.set(index, values[index], -1);
}
// Whether the player carries an item `code`.
bool holds(const World::Player& player, std::string_view code) {
    return std::ranges::contains(player.character.items, code, &d2d::d2s::Item::code);
}
// Put an item `code` in the player's pack.
void give(World::Player& player, const char* code) { player.character.items.emplace_back().code = code; }
// Set the player's level.
void set_clvl(World::Player& player, int clvl) { player.character.stats.values[d2d::d2s::kLevel] = std::uint32_t(clvl); }

// FUN_00591490: Charsi heard; the malus, the party's share and the chain.
Numbers said3(std::span<const int> fields) {
    QuestParty party(rules::ToolsQuest::kQuest, { 1, 1, 1 });
    auto& world = party.world;
    party.set(0, fields[8], fields[6]);
    set_clvl(*party.players[0], fields[7]);
    for (std::size_t index = 1; index < 3; ++index) {
        party.set(index, fields[8 + 3 * index], fields[6 + 3 * index]);
        set_clvl(*party.players[index], fields[7 + 3 * index]);
    }
    world.tools.state = fields[0];
    world.tools.log = fields[1];
    world.tools.active = fields[2] != 0;
    if (fields[5]) give(*party.players[0], "hdm");
    world.act1_said(fields[3], fields[4]);
    Numbers out{ world.tools.state, world.tools.log, world.tools.game_returned,
                 fields[5] != 0 && !holds(*party.players[0], "hdm"), world.andy.start_in > 0 };
    words(out, party);
    return out;
}

// FUN_00594960: the Tower's messages heard.
Numbers said5(std::span<const int> fields) {
    QuestParty party(rules::TowerQuest::kQuest, { 1, 1, 1 });
    auto& world = party.world;
    set_words(party, fields.subspan(7));
    world.tower.state = fields[0];
    world.tower.log = fields[1];
    world.tower.active = fields[2] != 0;
    world.tower.first_talk = fields[3] != 0;
    const int lead = party.players[0]->id;
    if (fields[4]) world.tower.due.add(lead);
    world.act1_said(fields[5], fields[6]);
    Numbers out{ world.tower.state, world.tower.log, world.tower.first_talk, world.tower.due.has(lead), world.tower.told.has(lead),
                 world.tools.state == 1, world.tower.news };
    words(out, party);
    return out;
}

// FUN_00595c60: the Sisters' messages heard.
Numbers said6(std::span<const int> fields) {
    QuestParty party(rules::AndyQuest::kQuest, { 1, 1, 1 });
    auto& world = party.world;
    set_words(party, fields.subspan(7));
    auto& quest = world.andy;
    quest.state = fields[0];
    quest.log = fields[1];
    quest.active = fields[2] != 0;
    const int lead = party.players[0]->id;
    if (fields[3]) quest.rewarded.add(lead);
    if (fields[4] & 1) quest.cain.add(lead);
    if (fields[4] & 2) quest.akara.add(lead);
    if (fields[4] & 4) quest.kashya.add(lead);
    world.act1_said(fields[5], fields[6]);
    Numbers out{ quest.state, quest.log, quest.cain_pending, quest.rewarded.has(lead),
                 int(quest.cain.has(lead)) | int(quest.akara.has(lead)) << 1 | int(quest.kashya.has(lead)) << 2 };
    words(out, party);
    return out;
}

// FUN_00595010 / FUN_00596010: the first player changes level.
Numbers enter(std::span<const int> fields, int word) {
    QuestParty party(word, { fields[4], 1, 1 });
    auto& world = party.world;
    set_words(party, fields.subspan(6));
    const int lead = party.players[0]->id;
    Level from{};
    from.id = fields[3];
    const bool tower = word == rules::TowerQuest::kQuest;
    auto& state = tower ? world.tower.state : world.andy.state;
    auto& log = tower ? world.tower.log : world.andy.log;
    auto& active = tower ? world.tower.active : world.andy.active;
    auto& list = tower ? world.tower.told : world.andy.rewarded;
    state = fields[0];
    log = fields[1];
    active = fields[2] != 0;
    if (fields[5]) list.add(lead);
    world.act1_enter(from, party.levels[0]);
    Numbers out{ state, log, tower ? world.tower.news : world.andy.news, list.has(lead) };
    words(out, party);
    return out;
}

// LAB_00591810 (quest 3's +0xac): the first player leaves level `from` for the Blood Moor.
Numbers enter_tools(std::span<const int> fields) {
    QuestParty party(rules::ToolsQuest::kQuest, { 2, 1, 1 });
    auto& world = party.world;
    set_words(party, fields.subspan(4));
    Level from{};
    from.id = fields[3];
    world.tools.state = fields[0];
    world.tools.log = fields[1];
    world.tools.active = fields[2] != 0;
    world.act1_enter(from, party.levels[0]);
    Numbers out{ world.tools.state, world.tools.log, world.tools.news };
    words(out, party);
    return out;
}

// FUN_00591ac0: the malus stand operated.
Numbers stand(std::span<const int> fields) {
    QuestParty party(rules::ToolsQuest::kQuest, { 28, 28, 28 });
    auto& world = party.world;
    set_words(party, fields.subspan(5));
    party.levels[0].npcs.emplace_back().operate_fn = rules::ToolsQuest::kStand;
    world.tools.state = fields[0];
    world.tools.log = fields[1];
    world.tools.active = fields[2] != 0;
    world.tools.dropped = fields[3] != 0;
    set_clvl(*party.players[0], fields[4]);
    world.malus_stand(0, 1000);
    Numbers out{ !fields[3] && world.tools.dropped, world.tools.state, world.tools.log, party.players[0]->voice_until != 0,
                 world.operated.contains({ world.level, 0 }), world.tools.news };
    words(out, party);
    return out;
}

// FUN_00594e70, then the tome's message 127 as d2d's one command.
Numbers tome(std::span<const int> fields) {
    QuestParty party(rules::TowerQuest::kQuest, { 4, 4, 4 });
    auto& world = party.world;
    set_words(party, fields.subspan(3));
    party.levels[0].npcs.emplace_back().operate_fn = rules::operate_fn::kMoldyTome;
    world.tower.state = fields[0];
    world.tower.log = fields[1];
    world.tower.active = fields[2] != 0;
    world.closed_at_join[std::size_t(rules::TowerQuest::kQuest)] = fields[2] == 0;
    world.apply(cmd::QuestMessage{ .npc = 0, .string = rules::TowerQuest::kTome }, 1000);
    Numbers out{ world.tower.state, world.tower.log, world.tower.news };
    words(out, party);
    return out;
}

// d2d's answer to one case line of quest_act1_events.py.
Numbers answer(const std::string& kind, std::span<const int> fields) {
    const auto want = [&](std::size_t count) { if (fields.size() != count) throw std::invalid_argument("a case of " + kind); };
    if (kind == "said3") { want(15); return said3(fields); }
    if (kind == "said5") { want(10); return said5(fields); }
    if (kind == "said6") { want(10); return said6(fields); }
    if (kind == "enter5") { want(9); return enter(fields, rules::TowerQuest::kQuest); }
    if (kind == "enter6") { want(9); return enter(fields, rules::AndyQuest::kQuest); }
    if (kind == "enter3") { want(7); return enter_tools(fields); }
    if (kind == "stand") { want(8); return stand(fields); }
    if (kind == "tome") { want(6); return tome(fields); }
    if (kind == "scroll") {
        want(2);
        QuestParty party(rules::CainQuest::kQuest, { 1, 1, 1 });
        party.world.cain.stones_done = fields[0] != 0;
        if (fields[1]) give(*party.players[0], "bkd");
        std::vector<rules::QuestMsg> out;
        party.world.act1_talk(out, rules::monster_ids::kAkara, true);
        return { fields[1] != 0 && !holds(*party.players[0], "bkd") };
    }
    rules::QuestBits bits{};
    rules::ToolsQuest quest;
    if (kind == "join3") {
        want(2);
        d2d::test::set_quest_word(bits, rules::ToolsQuest::kQuest, fields[0]);
        quest.join(bits, fields[1] != 0);
        return { quest.state, quest.log };
    }
    if (kind == "picked") {
        want(3);
        d2d::test::set_quest_word(bits, rules::ToolsQuest::kQuest, fields[2]);
        quest.state = fields[0];
        quest.log = fields[1];
        const bool line = quest.picked_up(bits);
        return { quest.log, line, quest.news, d2d::test::quest_word(bits, rules::ToolsQuest::kQuest) };
    }
    if (kind != "imbue") throw std::invalid_argument("no such case: " + kind);
    want(1);
    d2d::test::set_quest_word(bits, rules::ToolsQuest::kQuest, fields[0]);
    quest.imbued(bits);
    return { d2d::test::quest_word(bits, rules::ToolsQuest::kQuest) };
}
}  // namespace

// The frozen cases, or a case file's answers.
int main(int argc, char** argv) try {
    return d2d::test::run_oracle_cases(kCases, answer, argc, argv);
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
