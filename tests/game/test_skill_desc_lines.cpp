// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The SkillDesc line formats (FUN_004edea0 and SkillDesc.cpp's FUN_004ec090 ..
// FUN_004ed3f0) against game.exe's own answers on made-up rows
// (tools/emu/skill_desc_lines.py). No game data.
#include <skill_text.hpp>
#include <skills.hpp>

#include "../test_data.hpp"
#include "made_up_strings.hpp"

#include <array>
#include <cstdio>
#include <exception>
#include <string>
#include <utility>
#include <vector>

namespace {

struct Given {
    int func, level, calc_a, calc_b, texts, difficulty, etype, hitshift, emin, emax, elen, tohit, mindam, maxdam, mana, lvlmana,
        manashift, minmana, summon, hp_lo, hp_hi, a1_lo, a1_hi, aura_stat, aura_value, missile, m_etype, m_emin, m_emax,
        m_range, m_levrange, m_param1, divisor, mastery;
};

struct Case {
    Given given;
    int wrote;
    const char* line;
    const char* corner;
};

constexpr Case kCases[] = {
#include "test_skill_desc_lines_cases.inc"
};

constexpr int kSkill = 40, kSummon = 5, kGolem = 0x124;

// game.exe's EType (1 fire, 2 lightning, 3 magic, 4 cold, 5 poison; 0 none) as d2d numbers it.
int etype_of(int game_etype) {
    constexpr std::array<int, 6> kType{ -1, 0, 1, 4, 2, 3 };
    return kType[std::size_t(game_etype)];
}

// A calc that is just `value`.
d2d::rules::Calc constant(int value) { return d2d::rules::Calc{ { { d2d::rules::Calc::Const, value } } }; }

// The oracle's string table: "{id}" but for the punctuation and the line's own.
std::vector<d2d::test::Text> strings(int func) {
    std::vector<d2d::test::Text> texts{ { 0xf9b, "", " " }, { 0xf9d, "", ": " }, { 0xf9e, "", "\n" }, { 0xfa0, "", "/" }, { 0xfa1, "", "%" },
                                        { 0x1058, "", "Q%d" } };
    for (const int id : { 0xdc4, 0x109e, 0x10a0, 0x10a1, 0x10a2, 0x10a3, 0x10a4, 0x10a6, 0x10a9, 0x10aa, 0x10ab, 0x10ac, 0x10ae, 0x10b0,
                          0x10b3, 0x10b6, 0x10be, 0x10c0, 0x10c3, 0x10c6, 0x10e2, 0x2b0e }) {
        std::array<char, 16> tag{};
        std::snprintf(tag.data(), tag.size(), "{%x}", id);
        texts.push_back({ id, "", tag.data() });
    }
    texts.push_back({ 0x1801, "A", func == 40 ? "A%s:" : func == 51 || func == 66 ? "A<%d>" : "A." });
    texts.push_back({ 0x1802, "B", func == 71 ? "B<%d>" : "B." });
    texts.push_back({ 0x1803, "M", "M." });
    return texts;
}

// The case's rows: what the oracle's hooks answer for the same line.
d2d::test::TestData data_for(const Given& given) {
    d2d::test::TestData test;
    test.data.strings = d2d::test::made_up_table(strings(given.func));
    test.data.difficulty = given.difficulty;
    test.data.curse_divisor[std::size_t(given.difficulty)] = given.divisor;
    auto& skill = test.skill(kSkill, "made up");
    skill.etype = etype_of(given.etype);
    skill.hitshift = given.hitshift;
    skill.emin = given.emin;
    skill.emax = given.emax;
    skill.elen = given.elen;
    skill.tohit = given.tohit;
    skill.mindam = given.mindam;
    skill.maxdam = given.maxdam;
    skill.mana = given.mana;
    skill.lvlmana = given.lvlmana;
    skill.manashift = given.manashift;
    skill.minmana = given.minmana;
    skill.str_mana = "M";
    skill.summon = given.summon != 0 ? "summon" : "";
    skill.passive_stat[0] = given.aura_stat;
    skill.passive_calc[0] = constant(given.aura_value);
    if (given.missile != 0) skill.desc_missile[0] = "first";
    test.mon_level(10, 1, 1, 1, 1);
    for (const auto& [row, id] : { std::pair{ kSummon, "summon" }, std::pair{ kGolem, "firegolem" } }) {
        auto& type = test.monster(row, id);
        type.no_ratio = true;
        auto& diff = type.diff[std::size_t(given.difficulty)];
        diff.min_hp = given.hp_lo;
        diff.max_hp = given.hp_hi;
        diff.a1_min = given.a1_lo;
        diff.a1_max = given.a1_hi;
    }
    auto& first = test.data.missiles["first"];
    first.etype = etype_of(given.m_etype);
    first.emin = given.m_emin;
    first.emax = given.m_emax;
    first.range = given.m_range;
    first.lev_range = given.m_levrange;
    first.param1 = given.m_param1;
    first.sub = "second";
    auto& second = test.data.missiles["second"];
    second = first;
    second.range = given.m_range + 3;
    return test;
}

}  // namespace

// Each row's line, box and written flag from d2d's desc_line against game.exe's (FUN_004edea0).
int main() try {
    using namespace d2d::game;
    int failed = 0;
    for (const auto& test : kCases) {
        const auto& given = test.given;
        const auto made = data_for(given);
        const auto& skill = *made.data.skills.get(kSkill);
        d2d::rules::CalcEnv env;
        // Only format 22 reads a mastery the row's own numbers don't hold.
        env.stat = [&](int) { return given.func == 22 ? given.mastery : 0; };
        d2d::rules::Skill::DescLine line;
        line.func = given.func;
        if ((given.texts & 1) != 0) line.text_a = "A";
        if ((given.texts & 2) != 0) line.text_b = "B";
        line.calc_a = constant(given.calc_a);
        line.calc_b = constant(given.calc_b);
        skill_text::Builder out{ made.data, {}, {} };
        const bool wrote = skill_text::desc_line(out, made.data.skills, skill, env, given.level, line, 0);
        if (wrote != (test.wrote != 0) || out.text != test.line || out.corner != test.corner) {
            if (++failed <= 40)
                std::fprintf(stderr, "format %d level %d a %d b %d texts %d etype %d summon %d missile %d: game %d '%s' '%s', d2d %d '%s' '%s'\n",
                             given.func, given.level, given.calc_a, given.calc_b, given.texts, given.etype, given.summon, given.missile,
                             test.wrote, test.line, test.corner, int(wrote), out.text.c_str(), out.corner.c_str());
        }
    }
    if (failed != 0) std::fprintf(stderr, "%d lines differ\n", failed);
    return failed == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
