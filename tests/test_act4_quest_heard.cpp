// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Act 4's heard lines (FUN_005b39a0, FUN_005b4670), Terror's End's join (FUN_005b5080) and the player
// marks (LAB_005b3860, LAB_005b4560). rules::IzualQuest and rules::TerrorQuest against game.exe's answers
// (tools/emu/act4_quest_heard.py). Needs no game data.

#include "act4_quest_case.hpp"

#include <act4/izual.hpp>
#include <act4/terror.hpp>
#include <quest.hpp>

#include <cstdio>
#include <exception>
#include <sstream>
#include <stdexcept>
#include <string>

using namespace d2d::rules;

namespace {

// The act 4 words' set bits, `word.bit,...` or `-`.
std::string bits_text(const QuestBits& bits) {
    std::string out;
    for (int word = 0x18; word <= 0x1c; ++word)
        for (int bit = 0; bit < 16; ++bit)
            if (quest::bit(bits, word, bit)) out += (out.empty() ? "" : ",") + std::to_string(word) + "." + std::to_string(bit);
    return out.empty() ? "-" : out;
}

// d2d's answer to a case line (act4_quest_heard.py lists the forms).
std::string answer(const std::string& line) {
    std::istringstream fields(line);
    int seq = 0;
    std::string quest, kind, text;
    using d2d::test::read_in;
    const auto malformed = [&] { return std::invalid_argument("a malformed case line: " + line); };
    if (!(fields >> seq >> quest >> kind)) throw malformed();
    std::string out = std::to_string(seq);
    const auto add = [&](int value) { out += " " + std::to_string(value); };
    int npc = 0, string = 0, state = 0, third = 0, expansion = 0, difficulty = 0;
    if (kind == "mark") {
        if (!(fields >> text) || !read_in(fields, state, 0, 5) || !read_in(fields, third, 0, 1)) throw malformed();
        auto bits = act4_case::bits_of(text);
        if (quest == "a4q1") {
            IzualQuest izual;
            izual.state = state;
            izual.ghost_told = third != 0;
            izual.mark(bits);
        } else {
            TerrorQuest terror;
            terror.state = state;
            terror.log = third;
            terror.mark(bits);
        }
        return out + " " + bits_text(bits);
    }
    if (kind == "join") {
        if (!(fields >> text) || !read_in(fields, expansion, 0, 1) || !read_in(fields, difficulty, 0, 2)) throw malformed();
        auto bits = act4_case::bits_of(text);
        TerrorQuest terror;
        terror.join(bits, expansion != 0);
        add(terror.state);
        add(terror.log);
        return out + " " + bits_text(bits);
    }
    if (!read_in(fields, npc, 0, 1000) || !read_in(fields, string, 0, 30000) || !(fields >> text) || !read_in(fields, state, 0, 5)
        || !read_in(fields, third, 0, 5) || !read_in(fields, expansion, 0, 1) || !read_in(fields, difficulty, 0, 2))
        throw malformed();
    auto bits = act4_case::bits_of(text);
    if (quest == "a4q1") {
        constexpr int kPlayer = 7;
        IzualQuest izual;
        izual.state = state;
        izual.log = third;
        const auto heard = izual.said(bits, npc, string, kPlayer);
        for (const int value : { izual.state, izual.log, int(izual.heard), int(izual.ghost_told), heard.skill_points,
                                 int(heard.chain), int(izual.rewarded.has(kPlayer)), int(izual.news) })
            add(value);
    } else {
        TerrorQuest terror;
        terror.state = state;
        terror.portal_made = third != 0;
        const auto heard = terror.said(bits, npc, string, expansion != 0);
        for (const int value : { terror.state, int(terror.heard), int(heard.portal) }) add(value);
    }
    return out + " " + bits_text(bits);
}

// game.exe's answers to the oracle's cases.
constexpr act4_case::OracleCase kOracleCases[] = {
#include "act4_quest_heard_cases.inc"
};

}  // namespace

// The frozen answers; with --cases, the oracle's case file.
int main(int argc, char** argv) try {
    return act4_case::run(argc, argv, kOracleCases, answer);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_act4_quest_heard: %s\n", error.what());
    return 1;
}
