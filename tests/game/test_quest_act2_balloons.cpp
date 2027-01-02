// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Arcane Sanctuary's "!" (FUN_0059aca0) and the Summoner's talks
// (FUN_0059bbc0) against game.exe's own (tools/emu/quest_act2_balloons.py).
// No game data.
//   test_quest_act2_balloons CASES   d2d's answers, to diff with the oracle's
#include <act2/arcane.hpp>
#include <act2/summoner.hpp>
#include <quest.hpp>
#include <quest_case.hpp>

#include <cstdio>
#include <exception>
#include <span>
#include <stdexcept>
#include <string>

using d2d::rules::ArcaneQuest;
using d2d::rules::SummonerQuest;
using d2d::test::Numbers;

namespace {
constexpr int kPlayer = 1;
constexpr d2d::test::OracleCase kCases[] = {
#include "../quest_act2_balloons_cases.inc"
};

// d2d's answer to one case line.
Numbers answer(const std::string& kind, std::span<const int> fields) {
    if (fields.size() != 5) throw std::invalid_argument("a case of " + kind);
    d2d::rules::QuestBits bits{};
    if (kind == "alert") {
        ArcaneQuest arcane;
        d2d::test::set_quest_word(bits, ArcaneQuest::kQuest, fields[1]);
        arcane.state = fields[2];
        arcane.guard_state = fields[3];
        arcane.guard_new = fields[4] != 0;
        return { arcane.alert(bits, fields[0]) };
    }
    if (kind != "talk") throw std::invalid_argument("no such case: " + kind);
    SummonerQuest summoner;
    d2d::test::set_quest_word(bits, SummonerQuest::kQuest, fields[1]);
    summoner.state = fields[2];
    summoner.open = fields[3] != 0;
    if (fields[4] != 0) summoner.rewarded.add(kPlayer);
    const auto messages = summoner.talk(bits, fields[0], kPlayer);
    Numbers out{ static_cast<long long>(messages.size()) };
    for (const auto& message : messages) { out.push_back(message.string); out.push_back(message.greet); }
    return out;
}
}  // namespace

// The frozen cases against d2d, or a case file's answers.
int main(int argc, char** argv) try {
    return d2d::test::run_oracle_cases(kCases, answer, argc, argv);
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
