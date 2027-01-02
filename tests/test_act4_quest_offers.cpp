// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Act 4's quest lines and "!": the records' inits (FUN_005b3780, FUN_005b42b0, FUN_005b54c0), the talk
// callbacks (FUN_005b3bb0, FUN_005b4790 through FUN_00543790, FUN_005452c0) and the "!" callbacks
// (FUN_005b37f0, FUN_005b4450). rules::IzualQuest and rules::TerrorQuest against game.exe's answers
// (tools/emu/act4_quest_offers.py). Needs no game data.

#include "act4_quest_case.hpp"

#include <act4/izual.hpp>
#include <act4/opening.hpp>
#include <act4/terror.hpp>
#include <quest.hpp>

#include <cstdio>
#include <exception>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

using namespace d2d::rules;

namespace {

// d2d's answer to `seq init QUEST` or `seq QUEST talk|alert NPC BITS OPEN STATE EXPANSION DIFFICULTY PAID`.
std::string answer(const std::string& line) {
    std::istringstream fields(line);
    int seq = 0;
    std::string quest, kind;
    using d2d::test::read_in;
    if (!(fields >> seq >> quest)) throw std::invalid_argument("a malformed case line: " + line);
    std::string out = std::to_string(seq);
    if (quest == "init") {
        fields >> quest;
        const auto defaults = [&](int state, int log, int word) { return out + " " + std::to_string(state) + " " + std::to_string(log) + " " + std::to_string(word); };
        if (quest == "a4q0") return defaults(0, 0, Act4Opening::kQuest);
        if (quest == "a4q1") return defaults(IzualQuest{}.state, IzualQuest{}.log, IzualQuest::kQuest);
        return defaults(TerrorQuest{}.state, TerrorQuest{}.log, TerrorQuest::kQuest);
    }
    int npc = 0, open = 0, state = 0, expansion = 0, difficulty = 0, paid = 0;
    std::string bits_text;
    if (!(fields >> kind) || !read_in(fields, npc, 0, 1000) || !(fields >> bits_text) || !read_in(fields, open, 0, 1)
        || !read_in(fields, state, 0, 5) || !read_in(fields, expansion, 0, 1) || !read_in(fields, difficulty, 0, 2) || !read_in(fields, paid, 0, 1))
        throw std::invalid_argument("a malformed case line: " + line);
    const auto bits = act4_case::bits_of(bits_text);
    constexpr int kPlayer = 7;
    std::vector<QuestMsg> lines;
    bool alert = false;
    if (quest == "a4q1") {
        IzualQuest izual;
        izual.open = open != 0;
        izual.state = state;
        if (paid) izual.rewarded.add(kPlayer);
        lines = izual.talk(bits, npc, kPlayer);
        alert = izual.alert(bits, npc);
    } else {
        TerrorQuest terror;
        terror.open = open != 0;
        terror.state = state;
        lines = terror.talk(bits, npc, expansion != 0);
        alert = terror.alert(bits, npc, expansion != 0);
    }
    if (kind == "alert") return out + (alert ? " 1" : " 0");
    for (const auto& one : lines) out += " " + std::to_string(one.string) + ":" + std::to_string(int(one.greet));
    return out;
}

// game.exe's answers to the oracle's cases.
constexpr act4_case::OracleCase kOracleCases[] = {
#include "act4_quest_offers_cases.inc"
};

}  // namespace

// The frozen answers; with --cases, the oracle's case file.
int main(int argc, char** argv) try {
    return act4_case::run(argc, argv, kOracleCases, answer);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_act4_quest_offers: %s\n", error.what());
    return 1;
}
