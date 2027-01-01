// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What Smite (FUN_005ce9f0) and Sacrifice's start (FUN_005ce790) put in their hit, through Fight::skill_swing against
// game.exe's answers (tools/emu/skill_paladin_hits.py): Smite's damage takes Holy Shield's (state 0x65) and no other
// self state's, whenever it was cast. Made-up rows, no game data. --cases FILE: the answers to the oracle's case file.
#include <fight.hpp>
#include <gamedata.hpp>
#include <skills.hpp>

#include "case_input.hpp"
#include "skill_scene.hpp"
#include "test_data.hpp"

#include <cassert>
#include <cstdio>
#include <exception>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>

using namespace d2d::game;

namespace {

constexpr int kSacrifice = 96, kSmite = 97, kHolyShield = 117, kBattleOrders = 149, kLevel = 5;

struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "skill_paladin_hits_cases.inc"
};

// The made-up Smite, Sacrifice and Holy Shield rows.
d2d::test::TestData rows() {
    using d2d::rules::ServerDoFunction;
    using d2d::rules::ServerStartFunction;
    d2d::test::TestData test;
    auto& sacrifice = test.skill(kSacrifice, "Sacrifice");
    sacrifice.srvstfunc = ServerStartFunction::kSacrifice;
    sacrifice.srvdofunc = ServerDoFunction::kSacrifice;
    test.skill(kSmite, "Smite").srvdofunc = ServerDoFunction::kSmite;
    auto& shield = test.skill(kHolyShield, "Holy Shield");
    shield.srvstfunc = ServerStartFunction::kHolyShield;
    shield.srvdofunc = ServerDoFunction::kSelfState;
    shield.aurastate = "holyshield";
    shield.hitshift = 8;
    auto& orders = test.skill(kBattleOrders, "Battle Orders");
    orders.srvdofunc = ServerDoFunction::kSelfState;
    orders.aurastate = "battleorders";
    return test;
}

// d2d's line for a case line, as the oracle's `game` prints one.
std::string answer(d2d::test::SkillScene& scene, const std::string& line) {
    std::istringstream fields(line);
    using d2d::test::read_in;
    auto& fight = scene.world.fight;
    auto& actor = *scene.world.actor;
    auto& skills = scene.test.data.skills;
    const auto calc = [](d2d::rules::Skill& skill, std::size_t index, int value) { skill.calc[index].code = { { d2d::rules::Calc::Const, value } }; };
    char kind = 0;
    fields >> kind;
    if (kind == 's') {
        int low = 0, high = 0, holy = 0, holy_low = 0, holy_high = 0, others = 0, calc1 = 0, calc2 = 0, flags = 0;
        if (!read_in(fields, low, 0, 255) || !read_in(fields, high, 0, 255) || !read_in(fields, holy, 0, 1) || !read_in(fields, holy_low, 0, 255)
            || !read_in(fields, holy_high, 0, 255) || !read_in(fields, others, 0, 3) || !read_in(fields, calc1, 0, 1000)
            || !read_in(fields, calc2, 0, 250) || !read_in(fields, flags, 0, 0xffff))
            throw std::invalid_argument("a malformed case line: " + line);
        auto& smite = skills.rows[kSmite];
        calc(smite, 0, calc1);
        calc(smite, 1, calc2);
        smite.result_flags = flags;
        skills.rows[kHolyShield].mindam = holy_low;
        skills.rows[kHolyShield].maxdam = holy_high;
        actor.self_states.clear();
        if (others & 1) actor.self_states.push_back({ kBattleOrders, 3, ~0u });
        if (holy) actor.self_states.push_back({ kHolyShield, kLevel, ~0u });
        if (others & 2) actor.self_states.push_back({ kBattleOrders, 4, ~0u });
        const auto swing = fight.skill_swing(smite, kLevel, fight.calc_env(), true);
        return std::to_string((low << 8) + swing.skill_lo) + " " + std::to_string((high << 8) + swing.skill_hi) + " " + std::to_string(swing.ed_pct)
             + " " + std::to_string(swing.stun_ticks) + " " + std::to_string(int(swing.knockback));
    }
    int bonus = 0, calc1 = 0, srcdam = 0, flags = 0;
    if (kind != 'c' || !read_in(fields, bonus, 0, 1000) || !read_in(fields, calc1, 0, 1000) || !read_in(fields, srcdam, 0, 255)
        || !read_in(fields, flags, 0, 0xffff))
        throw std::invalid_argument("a malformed case line: " + line);
    auto& sacrifice = skills.rows[kSacrifice];
    sacrifice.tohit = bonus;
    calc(sacrifice, 0, calc1);
    sacrifice.srcdam = srcdam;
    sacrifice.result_flags = flags;
    actor.self_states.clear();
    const auto swing = fight.skill_swing(sacrifice, kLevel, fight.calc_env(), true);
    return std::to_string(swing.ar_pct) + " " + std::to_string(swing.ed_pct) + " " + std::to_string(swing.srcdam) + " " + std::to_string(int(swing.knockback));
}

}  // namespace

// game.exe's frozen answers; with --cases, the oracle's case file.
int main(int argc, char** argv) try {
    d2d::test::SkillScene scene(rows());
    if (argc > 2 && std::string_view(argv[1]) == "--cases") {
        std::ifstream input(argv[2]);
        if (!input) throw std::runtime_error(std::string("can't read ") + argv[2]);
        std::string line;
        while (std::getline(input, line))
            if (line.find_first_not_of(" \t\r") != std::string::npos) std::printf("%s\n", answer(scene, line).c_str());
        return 0;
    }
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases)
        if (const auto got = answer(scene, oracle_case.line); got != oracle_case.expect && ++wrong <= 5)
            std::fprintf(stderr, "game.exe '%s', d2d '%s' for %s\n", oracle_case.expect, got.c_str(), oracle_case.line);
    if (wrong) std::fprintf(stderr, "%d cases differ\n", wrong);
    assert(wrong == 0);
    std::puts("OK: Smite's (FUN_005ce9f0) and Sacrifice's (FUN_005ce790) hits");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_skill_paladin_hits: %s\n", error.what());
    return 1;
}
