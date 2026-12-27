// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// How many hits Fend starts with (FUN_005dae30) against game.exe's rows (tools/emu/ama_fend_start.py): one per enemy
// in reach, at most calc1. d2d counts the hits after the first in kicks_left (no hit and one hit both leave 0). The
// enemies are monsters and hostile players (FUN_0056bc80's walk and filter: a player counted when an enemy, living,
// in melee over a clear line), cast by the lead player and by a co-op partner. Fight::start_swing over made-up rows.
// Not covered: the reach itself, the hits (do 13: d2d's ring goes round monsters only, strike.cpp).

#include <character/character.hpp>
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

// A co-op partner standing at subtile (x, y).
Fight::Hero& partner(d2d::test::SkillScene& scene, int x, int y) {
    auto& joined = scene.world.join(Character{}, true);
    joined.player.x = d2d::test::at_subtile(x);
    joined.player.y = d2d::test::at_subtile(y);
    return joined;
}

// Which units are counted, players and monsters, by the walk's frozen rows and for either caster.
int check_players() {
    d2d::test::SkillScene scene(rows());
    scene.open.id = 2;                         // not a town
    scene.stand(200, 200);
    auto& fight = scene.world.fight;
    auto& lead = *scene.world.actor;
    auto& other = partner(scene, 201, 200);
    fight.heroes = { &lead, &other };
    fight.skill_level = [](int) { return 1; };
    scene.test.data.skills.rows[std::size_t(kFend)].calc[0] = d2d::rules::compile_calc("12", scene.test.data.skills.names);
    int checked = 0;
    for (const auto& row : kWalk) {
        fight.players_hostile = [&](const Fight::Hero&, const Fight::Hero&) { return row.player != 0 && row.enemy != 0; };
        fight.monsters.clear();
        scene.add(199, 200);                   // one monster beside the caster, always counted
        const int at_x = row.melee ? 202 : 208;
        other.player.x = d2d::test::at_subtile(at_x);
        other.pmode = row.player && row.dead ? d2d::game::kModeDD : -1;
        if (!row.player) {                     // the unit tested is a second monster: converted when not an enemy
            auto& unit = scene.add(at_x, 200);
            unit.align = row.enemy ? 0 : 2;
            if (row.dead) { unit.hit_points = 0; unit.mode = "DD"; }
        }
        scene.open.walk[std::size_t(200) * std::size_t(d2d::test::kSceneTiles * 5) + 201] = row.clear ? 0 : 0x04;
        assert(hits_after_first(scene, lead) == row.counted);   // the first monster's hit, then one for the unit counted
        ++checked;
    }
    // The partner casting, the lead player the enemy beside it; and two players and a monster, held to calc1.
    scene.open.walk[std::size_t(200) * std::size_t(d2d::test::kSceneTiles * 5) + 201] = 0;
    fight.players_hostile = [](const Fight::Hero&, const Fight::Hero&) { return true; };
    other.pmode = -1;
    other.player.x = d2d::test::at_subtile(201);
    fight.monsters.clear();
    assert(hits_after_first(scene, other) == 0 && hits_after_first(scene, lead) == 0);   // one enemy: one hit
    auto& third = partner(scene, 200, 201);
    fight.heroes = { &lead, &other, &third };
    scene.add(199, 200);
    assert(hits_after_first(scene, other) == 2 && hits_after_first(scene, lead) == 2);
    scene.test.data.skills.rows[std::size_t(kFend)].calc[0] = d2d::rules::compile_calc("2", scene.test.data.skills.names);
    assert(hits_after_first(scene, lead) == 1);
    return checked + 5;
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
    checked += check_players();
    std::printf("OK: %d Fend starts as game.exe's (FUN_005dae30)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_ama_fend_start: %s\n", error.what());
    return 1;
}
