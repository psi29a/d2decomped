// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Blaze's per-step do (FUN_005c9d90: none in a town, none without a new subtile) on the player and on a merc, and
// Fire Wall's makers (FUN_005c9ea0), through Fight against game.exe's answers (tools/emu/skill_fire_dos.py). Made-up
// rows, no game data. --cases FILE: the answers to the oracle's case file.
#include <fight.hpp>
#include <gamedata.hpp>
#include <skills.hpp>

#include "case_input.hpp"
#include "skill_scene.hpp"
#include "test_data.hpp"

#include <cassert>
#include <cmath>
#include <cstdio>
#include <exception>
#include <fstream>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

using namespace d2d::game;

namespace {

constexpr int kBlaze = 46, kFireWall = 51, kTown = 1, kField = 2;

struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "skill_fire_dos_cases.inc"
};

// The made-up skill and missile rows the two fire dos are cast on.
d2d::test::TestData rows() {
    d2d::test::TestData test;
    auto& blaze = test.skill(kBlaze, "Blaze");
    blaze.srvdofunc = d2d::rules::ServerDoFunction::kSelfStateWithMissile;
    blaze.aurastate = "blaze";
    blaze.srvmissilea = "blaze";
    auto& wall = test.skill(kFireWall, "Fire Wall");
    wall.srvdofunc = d2d::rules::ServerDoFunction::kMissileWall;
    wall.srvmissilea = "firewallmaker";
    wall.srvmissileb = "firewall";
    for (const char* name : { "blaze", "firewallmaker", "firewall" }) {
        auto& missile = test.data.missiles[name];
        missile.name = name;
        missile.range = 100;
    }
    return test;
}

// The missiles made, `row x y target_x target_y` each as the oracle prints them: row 10 is srvmissilea, 11 srvmissileb.
std::string made(d2d::test::SkillScene& scene) {
    std::string out;
    const auto subtile = [](float cells) { return int(std::floor(cells * 5)); };
    for (const auto& missile : scene.world.fight.pending) {
        const bool second = missile.info == &scene.test.data.missiles.at("firewall");
        const auto aim = missile.aim_at.value_or(std::pair{ 0.f, 0.f });
        if (!out.empty()) out += "; ";
        out += std::to_string(second ? 11 : 10) + " " + std::to_string(subtile(missile.x)) + " " + std::to_string(subtile(missile.y)) + " "
             + std::to_string(missile.aim_at ? subtile(aim.first) : 0) + " " + std::to_string(missile.aim_at ? subtile(aim.second) : 0);
    }
    scene.world.fight.pending.clear();
    return out.empty() ? "-" : out;
}

// d2d's line for a case line; a `b` line's from the player and, checked the same, from the merc.
std::string answer(d2d::test::SkillScene& scene, const std::string& line) {
    std::istringstream fields(line);
    using d2d::test::read_in;
    auto& fight = scene.world.fight;
    auto& actor = *scene.world.actor;
    char kind = 0;
    fields >> kind;
    if (kind == 'b') {
        int state = 0, moved = 0, town = 0, level = 0, x = 0, y = 0;
        if (!read_in(fields, state, 0, 1) || !read_in(fields, moved, 0, 1) || !read_in(fields, town, 0, 1) || !read_in(fields, level, 1, 99)
            || !read_in(fields, x, 0, 499) || !read_in(fields, y, 0, 499))
            throw std::invalid_argument("a malformed case line: " + line);
        scene.open.id = town ? kTown : kField;
        const std::pair before = moved ? std::pair{ -1, -1 } : std::pair{ x, y };
        actor.self_states.clear();
        actor.merc_self_states.clear();
        if (state) actor.self_states.push_back({ kBlaze, level, scene.now + 1000 });
        scene.stand(x, y);
        actor.player.walking = true;
        actor.blaze_subtile = before;
        actor.merc.reset();
        fight.buff_tick(scene.now);
        std::string player = made(scene);
        auto& merc = actor.merc.emplace();
        merc.stats.hit_points = merc.hit_points = 100;
        merc.unit.x = d2d::test::at_subtile(x);
        merc.unit.y = d2d::test::at_subtile(y);
        merc.unit.walking = true;
        actor.merc_blaze_subtile = before;
        if (state) actor.merc_self_states.push_back({ kBlaze, level, scene.now + 1000 });
        fight.merc_blaze(scene.now);
        if (const std::string mercs = made(scene); mercs != player) return "player " + player + ", merc " + mercs;
        return player;
    }
    int caster_x = 0, caster_y = 0, point_x = 0, point_y = 0, unit = 0, target_x = 0, target_y = 0, town = 0;
    if (kind != 'w' || !read_in(fields, caster_x, 0, 499) || !read_in(fields, caster_y, 0, 499) || !read_in(fields, point_x, 0, 499)
        || !read_in(fields, point_y, 0, 499) || !read_in(fields, unit, 0, 1) || !read_in(fields, target_x, 0, 499)
        || !read_in(fields, target_y, 0, 499) || !read_in(fields, town, 0, 0))
        throw std::invalid_argument("a malformed case line: " + line);
    scene.open.id = kField;
    fight.monsters.clear();
    if (unit) scene.add(target_x, target_y);
    const Fight::Caster caster{ .x = d2d::test::at_subtile(caster_x), .y = d2d::test::at_subtile(caster_y), .level = 5, .target = unit ? 0 : -1,
                                .to_x = d2d::test::at_subtile(point_x), .to_y = d2d::test::at_subtile(point_y) };
    fight.fire(*scene.test.data.skills.get(kFireWall), scene.now, caster);
    return made(scene);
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
    std::puts("OK: Blaze's per-step fire (FUN_005c9d90) and Fire Wall's makers (FUN_005c9ea0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_skill_fire_dos: %s\n", error.what());
    return 1;
}
