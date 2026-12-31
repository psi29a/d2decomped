// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Chilling Armor's bolt (FUN_005cab40) through Fight::return_fire against game.exe's answers
// (tools/emu/skill_armor_events.py): its missile, level and target, from where the wearer stands. Made-up rows, no
// game data. --cases FILE: the answers to the oracle's case file.
#include <ai/units.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <skills.hpp>
#include <world.hpp>

#include "case_input.hpp"
#include "skill_scene.hpp"
#include "test_data.hpp"

#include <cassert>
#include <cmath>
#include <cstdio>
#include <exception>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

using namespace d2d::game;

namespace {

constexpr int kSkill = 40, kBolt = 7;

struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "skill_armor_events_cases.inc"
};

// The subtile a cell position is in.
int subtile(float cells) { return int(std::floor(cells * 5)); }

// d2d's line for a case line, as the oracle's `game` prints one.
std::string answer(const std::string& line) {
    std::istringstream fields(line);
    using d2d::test::read_in;
    int merc = 0, level = 0, has_row = 0, wearer_x = 0, wearer_y = 0, shooter_x = 0, shooter_y = 0, there = 0;
    if (!(read_in(fields, merc, 0, 1) && read_in(fields, level, 1, 99) && read_in(fields, has_row, 0, 1) && read_in(fields, wearer_x, 1, 400)
          && read_in(fields, wearer_y, 1, 400) && read_in(fields, shooter_x, 1, 400) && read_in(fields, shooter_y, 1, 400) && read_in(fields, there, 0, 1)))
        throw std::invalid_argument("a malformed case line: " + line);

    d2d::test::TestData rows;
    auto& bolt = rows.data.missiles["bolt"];
    bolt.name = "bolt";
    bolt.id = kBolt;
    bolt.range = 50;
    auto& armor = rows.skill(kSkill, "Chilling Armor");
    armor.aurastate = "chillingarmor";
    if (has_row) armor.srvmissilea = "bolt";
    d2d::test::SkillScene scene(std::move(rows));
    auto& fight = scene.world.fight;
    auto& actor = *scene.world.actor;
    if (merc) {
        auto& hireling = actor.merc.emplace();
        hireling.hit_points = 100;
        hireling.mode = "NU";
        hireling.unit.x = d2d::test::at_subtile(wearer_x);
        hireling.unit.y = d2d::test::at_subtile(wearer_y);
        actor.merc_self_states.push_back({ .skill = kSkill, .level = level, .until = ~0u });
    } else {
        scene.stand(wearer_x, wearer_y);
        actor.self_states.push_back({ .skill = kSkill, .level = level, .until = ~0u });
    }
    const int shooter = there ? scene.add(shooter_x, shooter_y).id : 5000;

    Foe shot;
    shot.hireling = merc != 0;
    shot.fired_by.push_back(shooter);
    fight.pending.clear();
    fight.return_fire(shot, scene.now);
    assert(!fight.casting_merc);
    if (fight.pending.empty()) return "-";
    assert(fight.pending.size() == 1);
    const auto& made = fight.pending[0];
    assert(made.by_merc == (merc != 0) && made.aim_at);
    assert(subtile(made.x) == wearer_x && subtile(made.y) == wearer_y);
    return std::to_string(made.info->id) + " " + std::to_string(made.level) + " " + std::to_string(subtile(made.aim_at->first)) + " "
         + std::to_string(subtile(made.aim_at->second));
}

}  // namespace

// game.exe's frozen answers; with --cases, the oracle's case file.
int main(int argc, char** argv) try {
    if (argc > 2 && std::string_view(argv[1]) == "--cases") {
        std::ifstream input(argv[2]);
        if (!input) throw std::runtime_error(std::string("can't read ") + argv[2]);
        std::string line;
        while (std::getline(input, line))
            if (line.find_first_not_of(" \t\r") != std::string::npos) std::printf("%s\n", answer(line).c_str());
        return 0;
    }
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases)
        if (const auto got = answer(oracle_case.line); got != oracle_case.expect && ++wrong <= 8)
            std::fprintf(stderr, "game.exe '%s', d2d '%s' for %s\n", oracle_case.expect, got.c_str(), oracle_case.line);
    if (wrong) std::fprintf(stderr, "%d cases differ\n", wrong);
    assert(wrong == 0);
    std::puts("OK: Chilling Armor's bolt, the player's and the hireling's");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_skill_armor_events: %s\n", error.what());
    return 1;
}
