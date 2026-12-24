// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A monster missile's server hit functions through the REAL missiles_update (missile_flight.hpp):
// - hit 1 (FUN_005a9a70, impfireball): the unit it struck takes no blow of its own; its record, rolled
//   once, lands on every foe within the radius, the struck one too, and on none with ResultFlags 0
//   (catapult cold ball) or in a town (filter 0x100); where its flight ends with no unit it goes off the same.
// - hit 31 (FUN_005abd70, firehead): its owner is handed the element's roll for its life, and the
//   unit still takes the blow.
// - hit 55 (FUN_005acb60, baal inferno): a player loses sHitPar1 % of the mana and takes the blow; one
//   with none takes nothing and the missile ends; a pet (a monster unit) only the blow.
// - with no owner (FUN_005ad730's FUN_00552fd0) the unit takes no record at all.
// - a MissileSkill row's hit runs the struck unit's event 2 by its firing skill's share (FUN_0064a280).
// The rules under them hold to game.exe's own runs: test_missile_hit_rules.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level_ids.hpp>
#include <missile_flight.hpp>
#include <rules.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <span>
#include <vector>

using namespace d2d::game;

namespace {

struct Leeched { int owner = -1, rolled = -1; };

// One update frame at `now_ms`; the missiles left after it. `owned`: its shooter's unit is found (FUN_00552fd0).
std::size_t frame(const Level& level, std::vector<Missile>& missiles, std::span<Foe> foes, std::uint32_t now_ms, Leeched* leeched = nullptr,
                  bool owned = true) {
    d2d::rules::Rng rng(7);
    d2d::rules::Rng owner_seed(3);
    missiles_update(level, missiles, foes, rng, now_ms, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                    [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {},
                    [&](int) -> d2d::rules::Rng* { return owned ? &owner_seed : nullptr; }, [&](int owner, int rolled) {
                        if (leeched) *leeched = { owner, rolled };
                    });
    return missiles.size();
}

// A monster's standing missile of `info` at (4.1, 4.1), its fire `points` (an A2 El row, as put_missile_element makes it).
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

Foe foe_at(float x, float y) {
    Foe foe;
    foe.x = x; foe.y = y;
    return foe;
}

}  // namespace

int main() try {
    Level open;
    open.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    open.walk.assign(40 * 40, 0);

    // Hit 1: the struck foe, one 3 subtiles off (inside sHitPar1 5) and one 15 off.
    GameData::MissileInfo fireball;
    fireball.hit_func = 1; fireball.hit_par1 = 5; fireball.result_flags = 5;
    {
        std::array foes{ foe_at(4.1f, 4.1f), foe_at(4.7f, 4.1f), foe_at(7.1f, 4.1f) };
        std::vector missiles{ shot(fireball, 10) };
        missiles[0].area_radius = 5;
        const std::size_t left = frame(open, missiles, foes, 40);            // returns 1: it ends
        assert(left == 0);
        assert(foes[0].damage == 10 && foes[0].hits == 1);         // the struck one, by the area alone: one record
        assert(foes[1].damage == 10 && foes[2].damage == 0);
    }
    {
        GameData::MissileInfo cold = fireball;                     // catapult cold ball: ResultFlags 0
        cold.result_flags = 0;
        std::array foes{ foe_at(4.1f, 4.1f), foe_at(4.7f, 4.1f) };
        std::vector missiles{ shot(cold, 10) };
        missiles[0].area_radius = 1;
        const std::size_t left = frame(open, missiles, foes, 40);
        assert(left == 0);
        assert(foes[0].damage == 0 && foes[0].hits == 0 && foes[1].damage == 0);
    }
    {
        // Its flight's end with no unit on it (FUN_005adf10(0, 1)): the area there, once.
        std::array foes{ foe_at(4.5f, 4.1f) };
        std::vector missiles{ shot(fireball, 6) };
        missiles[0].area_radius = 5;
        missiles[0].dies = 40;
        foes[0].x = 4.7f;                                          // 3 subtiles off: no touch, in the radius
        const std::size_t left = frame(open, missiles, foes, 40);
        assert(left == 0);
        assert(foes[0].damage == 6 && foes[0].hits == 1);
    }
    {
        // In a town the walk's filter 0x100 (not in a town room) takes no one.
        Level town = open;
        town.id = d2d::rules::level_ids::kRogueEncampment;
        std::array foes{ foe_at(4.1f, 4.1f), foe_at(4.7f, 4.1f) };
        std::vector missiles{ shot(fireball, 10) };
        missiles[0].area_radius = 5;
        frame(town, missiles, foes, 40);
        assert(foes[0].damage == 0 && foes[0].hits == 0 && foes[1].damage == 0);
    }

    // Hit 24 (FUN_005a9bf0): its physical and its element on each foe within the radius, touched or where it lands.
    for (const bool touched : { true, false }) {
        GameData::MissileInfo pot;
        pot.hit_func = 24; pot.result_flags = 5; pot.always_explode = true;
        std::array foes{ foe_at(touched ? 4.1f : 4.3f, 4.1f), foe_at(4.7f, 4.1f) };
        std::vector missiles{ shot(pot, 4) };
        missiles[0].area_radius = 1;
        missiles[0].src.a2_min = missiles[0].src.a2_max = 3;
        if (!touched) missiles[0].dies = 40;
        const std::size_t left = frame(open, missiles, foes, 40);
        assert(left == 0 && foes[0].damage == 7 && foes[0].physical == 3 && foes[0].hits == 1 && foes[1].damage == 0);
    }

    // Hit 31: the owner's leech, then the blow.
    GameData::MissileInfo firehead;
    firehead.hit_func = 31; firehead.collide_kill = true;
    {
        std::array foes{ foe_at(4.1f, 4.1f) };
        std::vector missiles{ shot(firehead, 3) };
        Leeched leeched;
        const std::size_t left = frame(open, missiles, foes, 40, &leeched);     // CollideKill: 3, it ends
        assert(left == 0);
        assert(leeched.owner == 7 && leeched.rolled == 3 * 256);
        assert(foes[0].damage == 3);
    }

    // Hit 55: half the mana (sHitPar1 50) off a player, on through.
    GameData::MissileInfo inferno;
    inferno.hit_func = 55; inferno.hit_par1 = 50; inferno.collide_kill = true;
    {
        std::array foes{ foe_at(4.1f, 4.1f) };
        foes[0].mana = 1000 << 8;
        std::vector missiles{ shot(inferno, 4) };
        const std::size_t left = frame(open, missiles, foes, 40);              // 2 whatever its CollideKill
        assert(left == 1);
        assert(foes[0].mana_drop == 500 << 8 && foes[0].mana == 500 << 8 && foes[0].damage == 4);
    }
    {
        std::array foes{ foe_at(4.1f, 4.1f) };                      // no mana: 1, no damage, it ends
        std::vector missiles{ shot(inferno, 4) };
        const std::size_t left = frame(open, missiles, foes, 40);
        assert(left == 0);
        assert(foes[0].mana_drop == 0 && foes[0].damage == 0);
    }
    {
        std::array foes{ foe_at(4.1f, 4.1f) };                      // a pet (a monster unit): the blow alone
        foes[0].pet = true;
        foes[0].mana = 1000 << 8;
        std::vector missiles{ shot(inferno, 4) };
        const std::size_t left = frame(open, missiles, foes, 40);
        assert(left == 1);
        assert(foes[0].mana_drop == 0 && foes[0].damage == 4);
    }
    std::puts("OK: hits 1, 31 and 55 on a monster's missile (FUN_005a9a70, FUN_005abd70, FUN_005acb60)");

    // No owner: FUN_005ad730 makes no record (its FUN_00552fd0 on the missile, 0x5ad750), so the unit
    // takes nothing; the missile still ends on it (CollideKill).
    {
        GameData::MissileInfo arrow;
        arrow.collide_kill = true;
        std::array foes{ foe_at(4.1f, 4.1f) };
        std::vector missiles{ shot(arrow, 3) };
        missiles[0].owner = -1;                                  // made with no owner (FUN_0059fa30's owner null)
        const std::size_t left = frame(open, missiles, foes, 40, nullptr, false);
        assert(left == 0 && foes[0].damage == 0 && foes[0].hits == 0 && foes[0].blows.empty());
        std::vector owned{ shot(arrow, 3) };
        (void)frame(open, owned, foes, 40);
        assert(foes[0].damage == 3);
    }
    std::puts("OK: a monster's missile with no owner makes no record (FUN_005ad730)");

    // A MissileSkill row (firearrow) takes its weapon share from the skill that fired it (MonFireArrow's SrcDam
    // 128): its record carries hit flag 0x20, so the struck unit's event 2 runs; with no share it doesn't.
    {
        GameData::MissileInfo arrow;
        arrow.collide_kill = true;
        arrow.missile_skill = true;
        for (const int share : { 0, 128 }) {
            std::array foes{ foe_at(4.1f, 4.1f) };
            std::vector missiles{ shot(arrow, 3) };
            missiles[0].skill_share = share;
            (void)frame(open, missiles, foes, 40);
            assert(foes[0].blows.size() == 1 && foes[0].blows[0].struck_event == (share > 0));
        }
    }
    std::puts("OK: a MissileSkill row's share is its firing skill's (FUN_0064a280)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monster_missile_hits: %s\n", error.what());
    return 1;
}
