// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// How many hits Fend starts with (FUN_005dae30) against game.exe's rows (tools/emu/ama_fend_start.py): one per enemy
// in reach, at most calc1. d2d counts the hits after the first in kicks_left (no hit and one hit both leave 0). The
// units are FUN_0056bc80's walk's: an enemy, living, in melee over a clear line. Fight::start_swing over made-up rows.
// Not covered: hostile players, whom game.exe counts and d2d doesn't yet; the reach itself; the hits (do 13).

#include <fight.hpp>
#include <gamedata.hpp>
#include <skill_scene.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdio>
#include <exception>
#include <string>
#include <utility>

using namespace d2d::game;

namespace {

constexpr int kFend = 30;

struct Row { int enemies, calc1, clicked, count; };
constexpr Row kRows[] = {
#include <ama_fend_start_cases.inc>
};

// The made-up rows the casts read.
d2d::test::TestData rows() {
    d2d::test::TestData test;
    test.skill(0, "Attack");
    auto& fend = test.skill(kFend, "Fend");
    fend.srvstfunc = d2d::rules::ServerStartFunction::kFend;
    fend.srvdofunc = d2d::rules::ServerDoFunction::kRepeatedHit;
    return test;
}

struct Walked { int player, enemy, dead, melee, clear, counted; };
constexpr Walked kWalk[] = {
#include <ama_fend_start_walk_cases.inc>
};

// Fend from `caster` at (200, 200), a swing at nothing clicked: the hits after the first.
int hits_after_first(d2d::test::SkillScene& scene, Fight::Hero& caster) {
    scene.world.fight.act_as(caster);
    caster.attack_skill = kFend;
    caster.attack_mon = -1;
    caster.pmode = -1;
    scene.now += 4000;
    const bool started = scene.world.fight.start_swing(scene.now);
    assert(started);
    return caster.kicks_left;
}

// Which monsters are counted, by the walk's frozen rows. Its player rows aren't compared: d2d doesn't count them yet.
int check_walk() {
    d2d::test::SkillScene scene(rows());
    scene.open.id = 2;                         // not a town
    scene.stand(200, 200);
    auto& fight = scene.world.fight;
    fight.skill_level = [](int) { return 1; };
    scene.test.data.skills.rows[std::size_t(kFend)].calc[0] = d2d::rules::compile_calc("12", scene.test.data.skills.names);
    int checked = 0;
    for (const auto& row : kWalk) {
        if (row.player) continue;
        fight.monsters.clear();
        scene.add(199, 200);                   // one monster beside the caster, always counted
        auto& unit = scene.add(row.melee ? 202 : 208, 200);
        unit.align = row.enemy ? 0 : 2;        // converted when not an enemy
        if (row.dead) { unit.hit_points = 0; unit.mode = "DD"; }
        scene.open.walk[std::size_t(200) * std::size_t(d2d::test::kSceneTiles * 5) + 201] = row.clear ? 0 : 0x04;
        assert(hits_after_first(scene, *scene.world.actor) == row.counted);   // the first monster's hit, then one for the unit counted
        ++checked;
    }
    return checked;
}

}  // namespace

// Each frozen game.exe row against d2d's own function.
int main() try {
    d2d::test::SkillScene scene(rows());
    scene.open.id = 2;                             // Blood Moor's id: not a town
    scene.stand(200, 200);
    auto& fight = scene.world.fight;
    auto& actor = *scene.world.actor;
    fight.skill_level = [](int) { return 1; };
    constexpr std::array<std::pair<int, int>, 6> kBeside{ { { 1, 0 }, { -1, 0 }, { 0, 1 }, { 0, -1 }, { 1, 1 }, { -1, -1 } } };
    int checked = 0;
    for (const auto& row : kRows) {
        if (row.clicked && row.enemies == 0) continue;   // a click in reach is an enemy in reach
        scene.test.data.skills.rows[std::size_t(kFend)].calc[0] =
            d2d::rules::compile_calc(std::to_string(row.calc1), scene.test.data.skills.names);
        fight.monsters.clear();
        for (int enemy = 0; enemy < row.enemies; ++enemy)
            scene.add(200 + kBeside[std::size_t(enemy)].first, 200 + kBeside[std::size_t(enemy)].second);
        actor.attack_skill = kFend;
        actor.attack_mon = row.clicked ? 0 : -1;
        actor.pmode = -1;
        scene.now += 4000;
        const bool started = fight.start_swing(scene.now);
        assert(started);
        assert(actor.swing_skill == kFend);
        assert(actor.kicks_left == std::max(row.count, 1) - 1);
        ++checked;
    }
    checked += check_walk();
    std::printf("OK: %d Fend starts as game.exe's (FUN_005dae30)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_ama_fend_start: %s\n", error.what());
    return 1;
}
