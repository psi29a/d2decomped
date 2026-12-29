// SPDX-License-Identifier: GPL-3.0-or-later
// The quest_*_steps oracles' lines (tools/emu/_quest_world.py) in a test: a
// case and game.exe's answer, all numbers after the first word, a quest's 16
// flags as one of them.
#pragma once

#include <log.hpp>
#include <quests.hpp>

#include <cstddef>
#include <cstdio>
#include <fstream>
#include <functional>
#include <span>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::test {

struct OracleCase { std::string_view input, answer; };
using Numbers = std::vector<long long>;

// A quest's flags as one number, bit n the quest's bit n.
inline int quest_word(const rules::QuestBits& bits, int quest) {
    int word = 0;
    for (int bit = 0; bit < 16; ++bit) word |= int(rules::quest::bit(bits, quest, bit)) << bit;
    return word;
}
inline void set_quest_word(rules::QuestBits& bits, int quest, int word) {
    for (int bit = 0; bit < 16; ++bit) rules::quest::set(bits, quest, bit, (word >> bit & 1) != 0);
}

// d2d's answer to one case: its kind, its numbers.
using Answer = std::function<Numbers(const std::string& kind, std::span<const int> fields)>;

inline std::string answer_line(const Answer& answer, std::string_view input) {
    std::istringstream row{ std::string(input) };
    std::string kind;
    row >> kind;
    std::vector<int> fields;
    for (long long value = 0; row >> value;) fields.push_back(int(static_cast<unsigned>(value)));
    if (!row.eof()) throw std::invalid_argument("a malformed case line: " + std::string(input));
    std::string line;
    for (const auto value : answer(kind, fields)) line += (line.empty() ? "" : " ") + std::to_string(value);
    return line;
}

// The frozen cases against d2d, or with a file named, d2d's answers to its
// lines on stdout. The test's exit code.
inline int run_oracle_cases(std::span<const OracleCase> frozen, const Answer& answer, int argc, char** argv) {
    if (argc > 1) {
        log::set_level(log::Level::error);   // stdout is the answers
        std::ifstream file(argv[1]);
        if (!file) throw std::invalid_argument("the case file can't be opened");
        for (std::string line; std::getline(file, line);)
            if (line.find_first_not_of(" \t\r") != std::string::npos) std::puts(answer_line(answer, line).c_str());
        return 0;
    }
    int failures = 0;
    for (const auto& one : frozen)
        if (const auto got = answer_line(answer, one.input); got != one.answer) {
            std::fprintf(stderr, "FAIL: %s: %s, game.exe %s\n", std::string(one.input).c_str(), got.c_str(), std::string(one.answer).c_str());
            ++failures;
        }
    std::printf("%zu cases, %d differ\n", frozen.size(), failures);
    return failures ? 1 : 0;
}

// An NPC's talk blocks from a quest's kBlocks: the count, then NPC, string
// and whether it is a greeting of each.
template <class Blocks> Numbers block_row(const Blocks& blocks, int index) {
    const auto& block = blocks[std::size_t(index)];
    Numbers out{ static_cast<long long>(std::size(block)) };
    for (const auto& entry : block) { out.push_back(entry.npc); out.push_back(entry.string); out.push_back(entry.greet); }
    return out;
}

}  // namespace d2d::test
