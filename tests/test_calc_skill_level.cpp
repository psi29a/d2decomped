// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A calc's sklvl(id, at, operand) (FUN_00646c60): the calling skill's operand
// `at` is the level at which the named skill's operand is read. rules::eval_calc
// against game.exe's answers, and rules::calc_operand against its
// FUN_00646460 on the row operands (dm78 only from level 1: the oracle says
// why). Needs no game data.
// --cases FILE: the answers to tools/emu/calc_skill_level.py's case file.
#include <skills.hpp>

#include "case_input.hpp"

#include <cassert>
#include <cstdio>
#include <exception>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {

using d2d::rules::Calc;

// The two rows' skill ids, as the oracle plants them.
constexpr int kCaller = 1, kNamed = 2;

// One row from a case line: par1..par8, mana, lvlmana, manashift.
void read_row(std::istringstream& fields, d2d::rules::Skill& skill, const std::string& line) {
    using d2d::test::read_in;
    for (std::size_t k = 0; k < 8; ++k)
        if (!read_in(fields, skill.par[k], -100, 100)) throw std::invalid_argument("a malformed case line: " + line);
    if (!read_in(fields, skill.mana, -50, 50) || !read_in(fields, skill.lvlmana, -50, 50) || !read_in(fields, skill.manashift, 0, 6))
        throw std::invalid_argument("a malformed case line: " + line);
}

// d2d's `seq direct nested` for a case line.
std::string answer(const std::string& line) {
    std::istringstream fields(line);
    int seq = 0, lvl = 0, at_operand = 0, operand = 0;
    using d2d::test::read_in;
    if (!(fields >> seq) || !read_in(fields, lvl, -3, 60) || !read_in(fields, at_operand, 0, 42) || !read_in(fields, operand, 0, 42))
        throw std::invalid_argument("a malformed case line: " + line);
    d2d::rules::SkillTables tables;
    tables.rows.resize(3);
    for (const int id : { int{ kCaller }, int{ kNamed } }) {
        auto& skill = tables.rows[std::size_t(id)];
        skill.id = id;
        read_row(fields, skill, line);
    }
    const Calc nested{ { { Calc::Const, kNamed }, { Calc::Const, at_operand }, { Calc::Const, operand },
                         { Calc::Call, d2d::rules::kCalcSkillLevel } } };
    const d2d::rules::CalcEnv env;
    const int direct = d2d::rules::calc_operand(tables, tables.rows[kCaller], env, lvl, at_operand, 0);
    return std::to_string(seq) + " " + std::to_string(direct) + " " + std::to_string(d2d::rules::eval_calc(tables, nested, env, kCaller, lvl));
}

// Answers calc_skill_level.py's case file.
void run_cases(const char* path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error(std::string("can't read ") + path);
    std::string line;
    while (std::getline(input, line))
        if (line.find_first_not_of(" \t\r") != std::string::npos) std::printf("%s\n", answer(line).c_str());
}

// game.exe's answers to 300 cases.
struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "calc_skill_level_cases.inc"
};

}  // namespace

// game.exe's frozen answers; with --cases, the oracle's case file.
int main(int argc, char** argv) try {
    if (argc > 2 && std::string_view(argv[1]) == "--cases") {
        run_cases(argv[2]);
        return 0;
    }
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases)
        if (const auto got = answer(oracle_case.line); got != oracle_case.expect && ++wrong <= 5)
            std::fprintf(stderr, "sklvl: game.exe '%s', d2d '%s' for %s\n", oracle_case.expect, got.c_str(), oracle_case.line);
    assert(wrong == 0);
    std::puts("OK: sklvl (FUN_00646c60)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_calc_skill_level: %s\n", error.what());
    return 1;
}
