// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// More server hit functions on a monster's missile through the REAL missiles_update (missile_flight.hpp), each
// case against game.exe's own run of it, tools/emu/monster_hit_slots.py:
// - hit 56 (FUN_005acc50, diablogeddoncontrol): with an owner, its record walked over sHitPar1 subtiles of where
//   the flight ended, then HitSubMissile1 there; it returns 1, so a unit it struck takes no blow and it ends.
// - hit 12 (FUN_005aa730, chain lightning): returns 3, so the unit it struck takes the blow and it ends whatever
//   its CollideKill; the chain's hop (data +0x28 over 1) is not a monster's (ponytail).
// - hit 2 (FUN_005a9d80 -> FUN_005a9370, the catapult's plague ball): the unit it struck takes the blow and the
//   spokes go from its subtile (else the missile's): even ways in steps of sHitPar2, odd in steps of sHitPar1.
// - hit 50 (FUN_005ac800, plague vines trail): the unit it meets takes the blow (2, on) until its last sHitPar1
//   frames, then it is passed by (0).
#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <missile_flight.hpp>
#include <rules.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <span>
#include <vector>

using namespace d2d::game;

namespace {

struct ChainCase { int row, hit_par1, calc1, data, owner, target, found, ret, picks, radius, made; };
struct RingCase { int number, row, par1, par2, par3, sub1, sub2, target, owner, count; };
struct SpokeCase { int number, flags, start_x, start_y, way_x, way_y, velocity, loops; };
struct WiltCase { int row, hit_par1, flown, total, unit, ret; };
struct ControlCase { int row, hit_par1, sub, skill, calc1, owner, walked, radius, sub_class; };

#include "monster_hit_slots_cases.inc"

// One update frame at `now_ms`, its shooter's unit found when `owned`; the missiles left after it.
void frame(const Level& level, std::vector<Missile>& missiles, std::span<Foe> foes, std::uint32_t now_ms, bool owned = true) {
    d2d::rules::Rng rng(7);
    d2d::rules::Rng owner_seed(3);
    missiles_update(level, missiles, foes, rng, now_ms, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                    [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {},
                    [&](int) -> d2d::rules::Rng* { return owned ? &owner_seed : nullptr; });
}

// A monster's standing missile of `info` at (4.1, 4.1) carrying `points` of fire.
Missile shot(const GameData::MissileInfo& info, int points) {
    Missile missile;
    missile.info = &info;
    missile.x = missile.y = 4.1f;
    missile.born = 0; missile.dies = 4000;
    missile.owner = 7;
    missile.src.no_hit_roll = true;
    missile.src.unblockable = true;
    missile.src.elements[0] = { 0, 100, points, points, 0, "A2" };
    return missile;
}

// A foe `off` subtiles east of the missile's own (its subtile is 20).
Foe foe_off(int off) {
    Foe foe;
    foe.x = (20.5f + float(off)) / 5; foe.y = 4.1f;
    return foe;
}

}  // namespace

// Each hit function's cases against game.exe's own run of it (tools/emu/monster_hit_slots.py's cases): FUN_005acc50,
// FUN_005aa730, FUN_005a9d80 and FUN_005ac800.
int main() try {
    Level open;
    open.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    open.walk.assign(40 * 40, 0);

    int checked = 0;
    for (const auto& want : kControlCases) {
        // sHitPar1 under 1 is the skill's calc: the casts' area_radius (Missile::area_radius), only with a skill.
        const bool by_calc = want.hit_par1 < 1;
        GameData::MissileInfo sub;
        GameData::MissileInfo control;
        control.hit_func = 56; control.hit_par1 = want.hit_par1; control.result_flags = 5; control.collide_kill = false;
        if (want.sub >= 0) control.hit_sub_info = &sub;
        for (const bool touched : { false, true }) {
            // Its flight's end (FUN_005adf10(0, 1)), or a unit it meets: either way once.
            const int reach = want.walked ? want.radius : 1;
            std::array foes{ foe_off(touched ? 0 : reach), foe_off(reach + 1) };
            std::vector missiles{ shot(control, 6) };
            if (!touched) missiles[0].dies = 40;
            if (!want.owner) missiles[0].owner = -1;
            missiles[0].skill = want.skill ? 64 : -1;
            const int missiles_skill = missiles[0].skill;
            if (by_calc && want.skill) missiles[0].area_radius = std::max(want.calc1, 1);
            frame(open, missiles, foes, 40);
            const bool struck_by_area = foes[0].damage == 6;
            assert(struck_by_area == (want.walked == 1));                 // radius 0 reaches no one else either way
            assert(foes[0].hits == (want.walked == 1 ? 1 : 0));
            assert(foes[1].damage == 0);                                  // one subtile past the radius
            if (touched && want.walked == 1) assert(foes[0].blows.size() == 1);
            const std::size_t left = missiles.size();
            assert(left == (want.sub_class >= 0 ? 1u : 0u));              // it returned 1: spent, only the sub is left
            if (left) assert(missiles[0].info == &sub && missiles[0].x == 4.1f && missiles[0].skill == missiles_skill);   // FUN_0056ede0 hands on the skill
            ++checked;
        }
    }
    // Hit 12: always 3 in game.exe's runs (the only other return is a bad row's 1): a unit it meets takes the blow
    // and it ends, a CollideKill 0 row (267) included.
    int chained = 0;
    for (const auto& want : kChainCases) {
        if (!want.target || !want.owner || want.made) continue;       // the chain itself is not a monster's: only the ending is held to
        assert(want.ret == 3);
        GameData::MissileInfo bolt;
        bolt.hit_func = 12; bolt.hit_par1 = want.hit_par1; bolt.collide_kill = want.row != 267; bolt.result_flags = 5;
        std::array foes{ foe_off(0) };
        std::vector missiles{ shot(bolt, 4) };
        frame(open, missiles, foes, 40);
        assert(missiles.empty() && foes[0].damage == 4);
        ++chained;
    }
    assert(chained > 0);
    // Hit 2: each case's spokes, in order, against game.exe's own (the struck unit's subtile 21, else the missile's 20).
    int rings = 0;
    for (const auto& want : kRingCases) {
        GameData::MissileInfo sub;
        sub.param1 = want.sub1; sub.param2 = want.sub2; sub.range = 7;
        sub.sub_loop = 1; sub.sub_start = 10; sub.sub_stop = 19;
        GameData::MissileInfo ball;
        ball.hit_func = 2; ball.hit_par1 = want.par1; ball.hit_par2 = want.par2; ball.hit_par3 = want.par3;
        ball.hit_sub_info = &sub; ball.collide_kill = want.row == 436; ball.result_flags = 5;
        std::array foes{ foe_off(1) };
        std::vector missiles{ shot(ball, 4) };
        if (want.target == 0) missiles[0].dies = 40;
        if (!want.owner) missiles[0].owner = -1;
        missiles[0].skill = 77;                                       // [0xb]: FUN_005a9d80 hands the skill on
        frame(open, missiles, foes, 40, want.owner != 0);
        assert(int(missiles.size()) == want.count);                   // it ended (3), the spokes are all that is left
        assert(foes[0].damage == (want.target && want.owner ? 4 : 0));  // the unit takes the blow, with an owner
        std::size_t next = 0;
        for (const auto& spoke : kSpokeCases) {
            if (spoke.number != want.number) continue;
            assert(next < missiles.size());
            const auto& got = missiles[next++];
            const float speed = std::hypot(got.velocity_x, got.velocity_y), span = std::hypot(float(spoke.way_x), float(spoke.way_y));
            assert(std::abs(speed - missile_speed(spoke.velocity * 75 / 100)) < 1e-4f);
            if (spoke.velocity == 0) assert(speed == 0);          // a sub with no Param: it stands where it is sent
            else assert(std::abs(got.velocity_x / speed - float(spoke.way_x) / span) < 1e-4f && std::abs(got.velocity_y / speed - float(spoke.way_y) / span) < 1e-4f);
            assert(got.skill == 77);
            assert(std::abs(got.x - (want.target ? 21.5f : 20.5f) / 5) < 1e-4f);
            assert(got.dies == 40 + std::uint32_t((sub.range + ((spoke.flags & 8) ? 9 * spoke.loops : 0)) * 40));
        }
        assert(next == missiles.size());
        ++rings;
    }
    assert(rings > 0);
    // Hit 50: a standing trail piece born at 0 with `total` frames, a foe on it at frame flown + 1.
    int wilted = 0;
    for (const auto& want : kWiltCases) {
        if (!want.unit || want.flown + 1 >= want.total) continue;   // no unit: no strike to test; the last frame is its flight's end
        GameData::MissileInfo trail;
        trail.hit_func = 50; trail.hit_par1 = want.hit_par1; trail.collide_kill = false;
        std::array foes{ foe_off(0) };
        std::vector missiles{ shot(trail, 5) };
        missiles[0].dies = std::uint32_t(want.total) * 40;
        frame(open, missiles, foes, std::uint32_t(want.flown + 1) * 40);
        const bool struck = want.ret == 2;
        assert(foes[0].damage == (struck ? 5 : 0));
        assert(missiles.size() == 1);                                // 2 and 0 both fly on
        wilted += !struck;
    }
    assert(wilted > 0);
    std::printf("OK: hits 12, 2, 56 and 50 (FUN_005aa730, FUN_005a9d80, FUN_005acc50, FUN_005ac800) on %d + %d + %d cases of game.exe's own\n", checked, rings, int(std::size(kWiltCases)));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monster_hit_slots: %s\n", error.what());
    return 1;
}
