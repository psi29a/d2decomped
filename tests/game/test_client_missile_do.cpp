// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d client missile launcher verification (Issue #1271):
// replays frozen oracle outputs from tools/emu/client_missile_do.py
// (tests/client_missile_do_cases.inc) and regression-tests Twister's
// anim_rate (cltdo 68, FUN_004f18f0 -> 0x100) alongside Firestorm (0x200)
// and Tornado (0x200).
// Zero-MPQ test using d2d::test::TestData.

#include <ai/units.hpp>
#include <character.hpp>
#include <d2s.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <missiles.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string_view>
#include <utility>

using namespace d2d::game;
using d2d::rules::Calc;
using d2d::rules::ServerDoFunction;

namespace {

#include "../client_missile_do_cases.inc"

constexpr std::uint32_t kNowMs = 1000;

Calc make_const(int value) {
    Calc calc;
    calc.code = { { Calc::Const, value } };
    return calc;
}

void add_missile(GameData& data, const char* name, int id, int range = 20, int vel = 12) {
    GameData::MissileInfo info;
    info.name = name;
    info.id = id;
    info.range = range;
    info.vel = vel;
    info.hitshift = 8;
    data.missiles.emplace(name, std::move(info));
}

void clear_shots(Fight& fight) {
    fight.missiles.clear();
    fight.pending.clear();
}

int subtile_of(float coord) {
    return int(std::floor(coord * 5.f));
}

}  // namespace

int main() try {
    d2d::test::TestData test;
    add_missile(test.data, "mis_a", 10, 20, 12);
    add_missile(test.data, "mis_b", 11, 20, 12);

    Level open;
    open.id = 1;
    open.ds1 = d2d::ds1::Map(40, 40, 1, 1);
    open.walk.assign(std::size_t(40 * 5) * std::size_t(40 * 5), std::uint16_t(0));
    open.rooms.push_back({ .x = 0, .y = 0, .width = 40, .height = 40 });

    World world(&test.data, -1, -1);
    Character hero;
    hero.character_class = d2d::d2s::kDruid;
    hero.name = "Druid";
    world.enter(hero);
    world.level = &open;
    world.fight.enter(&open);
    auto& fight = world.fight;

    int replayed = 0;

    // 1. Replay frozen fan cases (004f4610 -> 004c5390/004c53d0) through rules::missile_fan and Fight::fire.
    for (const auto& row : kFanCases) {
        const auto shots = d2d::rules::missile_fan(row.from_x, row.from_y, row.to_x, row.to_y, row.count, 0);
        assert(int(shots.size()) == row.count);
        assert(shots.front().x == row.first_x && shots.front().y == row.first_y);
        assert(shots.back().x == row.last_x && shots.back().y == row.last_y);

        if (std::string_view(row.name) == "fan_a_5") {
            auto& skill = test.skill(1, "Fan");
            skill.srvdofunc = ServerDoFunction::kMissileFan;
            skill.srvmissilea = "mis_a";
            skill.calc[0] = make_const(row.count);
            skill.calc[2] = make_const(0);
            auto caster = fight.player_caster(skill.id);
            caster.x = (float(row.from_x) + 0.5f) / 5.f;
            caster.y = (float(row.from_y) + 0.5f) / 5.f;
            caster.to_x = (float(row.to_x) + 0.5f) / 5.f;
            caster.to_y = (float(row.to_y) + 0.5f) / 5.f;
            clear_shots(fight);
            fight.fire(skill, kNowMs, caster);
            assert(int(fight.pending.size()) == row.count);
            assert(fight.pending.front().aim_at.has_value());
            assert(subtile_of(fight.pending.front().aim_at->first) == row.first_x);
            assert(subtile_of(fight.pending.front().aim_at->second) == row.first_y);
            assert(subtile_of(fight.pending.back().aim_at->first) == row.last_x);
            assert(subtile_of(fight.pending.back().aim_at->second) == row.last_y);
        }
        ++replayed;
    }

    // 2. Replay frozen wind cases (004f1850/004f18f0/004f1990) through Fight::fire,
    //    verifying shot counts, wandering bolt indices, and exact anim_rate (incl. Twister 0x100).
    for (const auto& row : kWindCases) {
        const std::string_view kind(row.name);
        const bool firestorm = kind == "firestorm";
        const int clt_do = firestorm ? 67 : (kind == "twister" ? 68 : 69);
        auto& skill = test.skill(10 + clt_do, row.name);
        skill.srvdofunc = firestorm ? ServerDoFunction::kFirestorm : ServerDoFunction::kWindMissile;
        skill.clt_do_func = clt_do;
        skill.srvmissilea = "mis_a";
        skill.calc[0] = make_const(row.count);
        auto caster = fight.player_caster(skill.id);
        caster.x = 20.1f;
        caster.y = 20.1f;
        caster.to_x = 22.1f;
        caster.to_y = 20.1f;
        clear_shots(fight);
        fight.fire(skill, kNowMs, caster);
        assert(int(fight.pending.size()) == row.count);
        int straight = 0;
        int wander = 0;
        for (const auto& shot : fight.pending) {
            assert(shot.anim_rate == row.rate);
            if (shot.bolt < 0) ++straight;
            else ++wander;
        }
        assert(straight == row.straight);
        assert(wander == row.wander);
        ++replayed;
    }

    // 3. Replay frozen Volcano case (004f1f20) through Fight::fire.
    for (const auto& row : kVolcanoCases) {
        if (std::string_view(row.name) != "volcano_both") continue;
        auto& skill = test.skill(20, "Volcano");
        skill.srvdofunc = ServerDoFunction::kVolcano;
        skill.srvmissilea = "mis_a";
        skill.clt_missile_abc = { "mis_b", "", "" };
        auto caster = fight.player_caster(skill.id);
        caster.x = 20.1f;
        caster.y = 20.1f;
        caster.to_x = 21.1f;
        caster.to_y = 20.1f;
        clear_shots(fight);
        fight.fire(skill, kNowMs, caster);
        // Server launches srvmissilea ("mis_a"); lay_sight pushes cltmissilea ("mis_b", visual_only) into pending.
        assert(int(fight.pending.size()) == row.spawns);
        assert(fight.pending[0].info->id == 10 && !fight.pending[0].visual_only);
        assert(fight.pending[1].info->id == 11 && fight.pending[1].visual_only);
        ++replayed;
    }

    // 4. Replay frozen Guided Arrow cases (004f47b0) through Fight::fire (with vs without target).
    for (const auto& row : kGuidedCases) {
        auto& skill = test.skill(30, "Guided");
        skill.srvdofunc = ServerDoFunction::kGuidedMissile;
        skill.srvmissilea = "mis_a";
        skill.calc[0] = make_const(0);
        fight.monsters.clear();
        if (row.has_target) {
            Monster foe;
            foe.id = 1;
            foe.hit_points = 100;
            foe.unit.x = (100.f + float(row.dx) + 0.5f) / 5.f;
            foe.unit.y = (200.f + float(row.dy) + 0.5f) / 5.f;
            fight.monsters.push_back(std::move(foe));
        }
        auto caster = fight.player_caster(skill.id);
        caster.x = 20.1f;
        caster.y = 40.1f;
        caster.to_x = (100.f + float(row.dx) + 0.5f) / 5.f;
        caster.to_y = (200.f + float(row.dy) + 0.5f) / 5.f;
        caster.target = row.has_target ? 0 : -1;
        clear_shots(fight);
        fight.fire(skill, kNowMs, caster);
        assert(fight.pending.size() == 1);
        const auto& shot = fight.pending.front();
        if (row.has_target) {
            assert(shot.target == 0);
            assert(shot.guide != Missile::Guide::kToPoint);
        } else {
            assert(shot.target == -1);
            assert(shot.guide == Missile::Guide::kToPoint);
        }
        ++replayed;
    }

    // Note: kFanUpscaleCases (6), kFanPerpCases (5), and client-only Volcano rows (3)
    // are client-hook-only dump rows verified directly by tools/emu/client_missile_do.py.
    std::printf("OK: replayed %d oracle cases including Twister anim_rate 0x100 (14 client/hook-only dump rows covered by client_missile_do.py)\n", replayed);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_client_missile_do: %s\n", error.what());
    return 1;
}
