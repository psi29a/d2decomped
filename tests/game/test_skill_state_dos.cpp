// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A self state's length (FUN_005c9c10), Enchant's holder, length and stats (FUN_005ca030) and Chain Lightning's hops
// (FUN_005ca1b0), through Fight against game.exe's answers (tools/emu/skill_state_dos.py). Made-up rows, no game data.
// --cases FILE: the answers to the oracle's case file.
#include <fight.hpp>
#include <gamedata.hpp>
#include <skills.hpp>

#include "case_input.hpp"
#include "skill_scene.hpp"
#include "test_data.hpp"

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>

using namespace d2d::game;

namespace {

constexpr int kSkill = 53, kLevel = 5, kMercId = 7001, kOtherId = 7002;
constexpr std::array<int, 6> kStats{ 21, 22, 23, 24, 25, 26 };

struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "skill_state_dos_cases.inc"
};

// The made-up rows for the self state, Enchant and Chain Lightning.
d2d::test::TestData rows() {
    d2d::test::TestData test;
    auto& skill = test.skill(kSkill, "Skill");
    skill.srvmissilea = "bolt";
    skill.aurastat = kStats;
    auto& bolt = test.data.missiles["bolt"];
    bolt.name = "bolt";
    bolt.range = 100;
    return test;
}

// d2d's line for a case line, as the oracle's `game` prints one.
std::string answer(d2d::test::SkillScene& scene, const std::string& line) {
    std::istringstream fields(line);
    using d2d::test::read_in;
    auto& fight = scene.world.fight;
    auto& actor = *scene.world.actor;
    auto& skill = scene.test.data.skills.rows[kSkill];
    const auto constant = [](d2d::rules::Calc& calc, int value) { calc.code = { { d2d::rules::Calc::Const, value } }; };
    fight.skill_level = [](int) { return kLevel; };
    actor.self_states.clear();
    actor.merc_self_states.clear();
    fight.pending.clear();
    char kind = 0;
    int first = 0;
    fields >> kind;
    if (!read_in(fields, first, 0, 100000)) throw std::invalid_argument("a malformed case line: " + line);
    if (kind == 'c') {
        skill.srvdofunc = d2d::rules::ServerDoFunction::kChainLightning;
        constant(skill.calc[0], first);
        fight.fire(skill, scene.now, { .level = kLevel, .to_x = 3, .to_y = 4 });
        assert(fight.pending.size() == 1);
        return std::to_string(fight.pending.front().hops);
    }
    constant(skill.auralen, first);
    const auto frames = [&](const Fight::Hero::SelfState& state) { return std::to_string((state.until - scene.now) / 40); };
    if (kind == 's') {
        skill.srvdofunc = d2d::rules::ServerDoFunction::kSelfStateWithMissile;
        skill.aurastate = "blaze";
        const bool started = fight.start_state(skill, kLevel, scene.now);
        assert(started && actor.self_states.size() == 1);
        const auto& state = actor.self_states.front();
        return frames(state) + " " + std::to_string(state.skill) + " " + std::to_string(state.level);
    }
    if (kind != 'a' && kind != 'e') throw std::invalid_argument("a malformed case line: " + line);
    skill.srvdofunc = d2d::rules::ServerDoFunction::kEnchant;
    skill.aurastate = "enchant";
    for (std::size_t index = 0; index < kStats.size(); ++index) {
        int value = 0;
        if (!read_in(fields, value, 0, 100000)) throw std::invalid_argument("a malformed case line: " + line);
        constant(skill.aura_calc[index], value);
    }
    auto& merc = actor.merc.emplace();
    merc.id = kMercId;
    merc.stats.hit_points = merc.hit_points = 100;
    actor.cast_unit = kind == 'a' ? kMercId : kOtherId;
    actor.cast_unit_type = 1;
    if (!fight.enchant_unit(skill, kLevel, scene.now)) static_cast<void>(fight.start_state(skill, kLevel, scene.now));
    const bool on_target = !actor.merc_self_states.empty();
    const auto& states = on_target ? actor.merc_self_states : actor.self_states;
    assert(states.size() == 1 && actor.self_states.empty() == on_target);
    std::string out = std::string(on_target ? "target " : "caster ") + frames(states.front());
    for (std::size_t index = 0; index < kStats.size(); ++index)
        if (const int value = fight.state_stat(skill, states.front(), index, fight.calc_env()); value != 0)
            out += " " + std::to_string(kStats[index]) + ":" + std::to_string(value);
    return out;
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
    std::puts("OK: a self state's length (FUN_005c9c10), Enchant (FUN_005ca030) and Chain Lightning's hops (FUN_005ca1b0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_skill_state_dos: %s\n", error.what());
    return 1;
}
