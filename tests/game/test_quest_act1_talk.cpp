// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Act 1's quest talk, balloons, quest 3's log and the chain against game.exe's
// own functions (Quests/a1q3.cpp .. a1q6.cpp, tools/emu/quest_act1_talk.py):
// FUN_005916a0, FUN_00592580, FUN_00594c50, FUN_00595e20, FUN_00591c30,
// FUN_005952c0, FUN_005967f0, FUN_00591d30, FUN_00591e40 and FUN_00595240.
// No game data.
//   test_quest_act1_talk CASES   d2d's answers, to diff with the oracle's
#include <act1/andariel.hpp>
#include <act1/cain.hpp>
#include <act1/chain.hpp>
#include <act1/tools.hpp>
#include <act1/tower.hpp>
#include <d2s_items.hpp>
#include <quest.hpp>
#include <quest_case.hpp>
#include <quest_party.hpp>
#include <world.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>

using namespace d2d::game;
namespace rules = d2d::rules;
using d2d::test::Numbers;

namespace {
constexpr d2d::test::OracleCase kCases[] = {
#include "../quest_act1_talk_cases.inc"
};
constexpr int kLead = 1;

// A talk's or a balloon's case: state, open, NPC, flags, lists, items, clvl.
struct Asked {
    int state, active, npc, word, lists, items, clvl;
    // The case's fields after the quest word.
    explicit Asked(std::span<const int> fields)
        : state(fields[1]), active(fields[2]), npc(fields[3]), word(fields[4]), lists(fields[5]), items(fields[6]), clvl(fields[7]) {}
    // Whether the first player is in list `bit`.
    [[nodiscard]] bool listed(int bit) const { return (lists >> bit & 1) != 0; }
};

// A talk as the oracle prints it: count, then string and greeting.
Numbers lines(const std::vector<rules::QuestMsg>& said) {
    Numbers out{ static_cast<long long>(said.size()) };
    for (const auto& message : said) { out.push_back(message.string); out.push_back(message.greet); }
    return out;
}

// FUN_005916a0 / FUN_00591c30: Tools of the Trade's talk and balloon.
Numbers tools_asked(const std::string& kind, const Asked& asked, const rules::QuestBits& bits) {
    rules::ToolsQuest quest;
    quest.state = asked.state;
    quest.active = asked.active != 0;
    if (kind == "talk") return lines(quest.talk(bits, asked.npc, asked.items != 0, asked.clvl));
    return { quest.alert(bits, asked.npc, asked.items != 0, asked.clvl) };
}

// FUN_00592580: The Search for Cain's talk.
Numbers cain_asked(const Asked& asked, const rules::QuestBits& bits) {
    rules::CainQuest quest;
    quest.state = asked.state;
    quest.active = asked.active != 0;
    if (asked.listed(0)) quest.missed.add(kLead);
    if (asked.listed(1)) quest.thanked.add(kLead);
    if (asked.listed(2)) quest.rewarded.add(kLead);
    return lines(quest.talk(bits, asked.npc, asked.items != 0, kLead));
}

// FUN_00594c50 / FUN_005952c0: The Forgotten Tower's talk and balloon.
Numbers tower_asked(const std::string& kind, const Asked& asked, const rules::QuestBits& bits) {
    rules::TowerQuest quest;
    quest.state = asked.state;
    quest.active = asked.active != 0;
    if (asked.listed(0)) quest.told.add(kLead);
    if (asked.listed(1)) quest.due.add(kLead);
    if (kind == "talk") return lines(quest.talk(bits, asked.npc, kLead));
    return { quest.alert(bits, asked.npc, kLead) };
}

// FUN_00595e20 / FUN_005967f0: Sisters to the Slaughter's talk and balloon.
Numbers andy_asked(const std::string& kind, const Asked& asked, const rules::QuestBits& bits) {
    rules::AndyQuest quest;
    quest.state = asked.state;
    quest.active = asked.active != 0;
    if (asked.listed(0)) quest.cain.add(kLead);
    if (asked.listed(1)) quest.akara.add(kLead);
    if (asked.listed(2)) quest.kashya.add(kLead);
    if (asked.listed(3)) quest.rewarded.add(kLead);
    if (kind == "talk") return lines(quest.talk(bits, asked.npc, kLead));
    return { quest.alert(bits, asked.npc, kLead) };
}

// FUN_00591d30 (FUN_00591cd0): quest 3's log state as the World sends it, a party mate holding the malus too.
Numbers tools_log(std::span<const int> fields) {
    d2d::test::QuestParty party(rules::ToolsQuest::kQuest, { 1, 1, 1 });
    auto& world = party.world;
    party.set(0, fields[3], 1);
    party.set(1, 0, 1);
    party.set(2, 0, -1);
    world.tools.state = fields[0];
    world.tools.active = fields[1] != 0;
    world.tools.log = fields[2];
    for (std::size_t index = 0; index < 2; ++index)
        if (fields[4 + index]) party.players[index]->character.items.emplace_back().code = "hdm";
    party.players[0]->character.stats.values[d2d::d2s::kLevel] = std::uint32_t(fields[6]);
    world.tools.game_returned = fields[7] != 0;
    rules::QuestLogStates log{};
    world.act1_log(log, world.quests());
    return { log[std::size_t(rules::ToolsQuest::kQuest)] };
}

// The records' set-ups: state and log.
Numbers init(int quest) {
    switch (quest) {
        case rules::ToolsQuest::kQuest: { const rules::ToolsQuest tools; return { tools.state, tools.log }; }
        case rules::CainQuest::kQuest: { const rules::CainQuest cain; return { cain.state, cain.log }; }
        case rules::TowerQuest::kQuest: { const rules::TowerQuest tower; return { tower.state, tower.log }; }
        default: { const rules::AndyQuest andy; return { andy.state, andy.log }; }
    }
}

// FUN_00591e40 / FUN_00595240: the chain reaching quest 3 and quest 5.
Numbers chain(std::span<const int> fields) {
    if (fields[0] == rules::ToolsQuest::kQuest) {
        rules::ToolsQuest quest;
        quest.state = fields[1];
        quest.active = fields[2] != 0;
        const bool passed = quest.open();
        return { quest.state, passed };
    }
    rules::TowerQuest quest;
    quest.state = fields[1];
    quest.active = fields[2] != 0;
    const bool passed = quest.chain();
    return { quest.state, passed };
}

// d2d's answer to one case line of quest_act1_talk.py.
Numbers answer(const std::string& kind, std::span<const int> fields) {
    const auto want = [&](std::size_t count) { if (fields.size() != count) throw std::invalid_argument("a case of " + kind); };
    if (kind == "init") { want(1); return init(fields[0]); }
    if (kind == "block") {
        want(2);
        const int index = fields[1];
        const auto checked = [&](const auto& blocks) {
            if (index < 0 || std::size_t(index) >= std::size(blocks)) throw std::invalid_argument("no such block");
            return d2d::test::block_row(blocks, index);
        };
        if (fields[0] == 3) return checked(rules::ToolsQuest::kBlocks);
        if (fields[0] == 4) return checked(rules::CainQuest::kBlocks);
        if (fields[0] == 5) return checked(rules::TowerQuest::kBlocks);
        return checked(rules::AndyQuest::kBlocks);
    }
    if (kind == "log") { want(8); return tools_log(fields); }
    if (kind == "chain") { want(3); return chain(fields); }
    if (kind != "talk" && kind != "balloon") throw std::invalid_argument("no such case: " + kind);
    want(8);
    if (fields[0] < 3 || fields[0] > 6) throw std::invalid_argument("no such quest");
    const Asked asked{ fields };
    rules::QuestBits bits{};
    d2d::test::set_quest_word(bits, fields[0], asked.word);
    if (fields[0] == 3) return tools_asked(kind, asked, bits);
    if (fields[0] == 4) return cain_asked(asked, bits);
    if (fields[0] == 5) return tower_asked(kind, asked, bits);
    return andy_asked(kind, asked, bits);
}
}  // namespace

// The frozen cases, or a case file's answers.
int main(int argc, char** argv) try {
    return d2d::test::run_oracle_cases(kCases, answer, argc, argv);
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
