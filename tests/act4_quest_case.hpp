// SPDX-License-Identifier: GPL-3.0-or-later
// What the act4_quest_* tests share: a case line's bits (`word.bit,...` or `-`) and the runner for the
// frozen cases or, with --cases FILE, the oracle's case file.
#pragma once

#include <quests.hpp>

#include "case_input.hpp"

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <fstream>
#include <span>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace act4_case {

struct OracleCase { const char* line; const char* expect; };

// The set bits of a case line.
inline d2d::rules::QuestBits bits_of(const std::string& text) {
    d2d::rules::QuestBits bits{};
    if (text == "-") return bits;
    std::istringstream list(text);
    std::string one;
    while (std::getline(list, one, ',')) {
        std::istringstream pair(one);
        int word = 0, bit = 0;
        char dot = 0;
        if (!d2d::test::read_in(pair, word, 0, 47) || !(pair >> dot) || dot != '.' || !d2d::test::read_in(pair, bit, 0, 15))
            throw std::invalid_argument("a malformed bit: " + one);
        d2d::rules::quest::set(bits, word, bit);
    }
    return bits;
}

// Prints the case file's answers, or checks the frozen ones.
template <typename Answer>
int run(int argc, char** argv, std::span<const OracleCase> cases, const Answer& answer) {
    if (argc > 2 && std::string_view(argv[1]) == "--cases") {
        std::ifstream input(argv[2]);
        if (!input) throw std::runtime_error(std::string("can't read ") + argv[2]);
        std::string line;
        while (std::getline(input, line))
            if (line.find_first_not_of(" \t\r") != std::string::npos) std::printf("%s\n", answer(line).c_str());
        return 0;
    }
    std::size_t wrong = 0;
    for (const auto& [line, expect] : cases)
        if (const auto got = answer(line); got != expect) {
            std::printf("%s: d2d %s, game.exe %s\n", line, got.c_str(), expect);
            ++wrong;
        }
    assert(wrong == 0);
    std::printf("%zu cases agree with game.exe\n", cases.size());
    return wrong == 0 ? 0 : 1;
}

}  // namespace act4_case
