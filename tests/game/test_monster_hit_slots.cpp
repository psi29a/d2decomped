// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// More server hit functions on a monster's missile through the REAL missiles_update (missile_flight.hpp), each
// case against game.exe's own run of it, tools/emu/monster_hit_slots.py:
// - hit 56 (FUN_005acc50, diablogeddoncontrol): with an owner, its record walked over sHitPar1 subtiles of where
//   the flight ended, then HitSubMissile1 there; it returns 1, so a unit it struck takes no blow and it ends.
// - hit 50 (FUN_005ac800, plague vines trail): the unit it meets takes the blow (2, on) until its last sHitPar1
//   frames, then it is passed by (0).
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <missile_flight.hpp>
#include <rules.hpp>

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

struct WiltCase { int row, hit_par1, flown, total, unit, ret; };
struct ControlCase { int row, hit_par1, sub, skill, calc1, owner, walked, radius, sub_class; };

#include "monster_hit_slots_cases.inc"

// One update frame at `now_ms`, its shooter's unit found; the missiles left after it.
void frame(const Level& level, std::vector<Missile>& missiles, std::span<Foe> foes, std::uint32_t now_ms) {
    d2d::rules::Rng rng(7);
    d2d::rules::Rng owner_seed(3);
    missiles_update(level, missiles, foes, rng, now_ms, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                    [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {},
                    [&](int) -> d2d::rules::Rng* { return &owner_seed; });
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
            if (by_calc && want.skill) missiles[0].area_radius = std::max(want.calc1, 1);
            frame(open, missiles, foes, 40);
            const bool struck_by_area = foes[0].damage == 6;
            assert(struck_by_area == (want.walked == 1));                 // radius 0 reaches no one else either way
            assert(foes[0].hits == (want.walked == 1 ? 1 : 0));
            assert(foes[1].damage == 0);                                  // one subtile past the radius
            if (touched && want.walked == 1) assert(foes[0].blows.size() == 1);
            const std::size_t left = missiles.size();
            assert(left == (want.sub_class >= 0 ? 1u : 0u));              // it returned 1: spent, only the sub is left
            if (left) assert(missiles[0].info == &sub && missiles[0].x == 4.1f);
            ++checked;
        }
    }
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
    std::printf("OK: hits 56 and 50 (FUN_005acc50, FUN_005ac800) on %d + %d cases of game.exe's own\n", checked, int(std::size(kWiltCases)));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monster_hit_slots: %s\n", error.what());
    return 1;
}
