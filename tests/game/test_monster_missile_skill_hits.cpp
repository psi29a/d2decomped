// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The server hit functions of a monster's missile that read its target, through the real
// missiles_update; game.exe's own runs of them are tools/emu/monster_hit_rest.py:
// - hit 10 (FUN_005aa650, the knights' Bone Spirit): a guided one passes by every unit but its target.
#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <missile_flight.hpp>
#include <rules.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <vector>

using namespace d2d::game;

namespace {

// One update frame at `now_ms`, its shooter's unit found.
void frame(const Level& level, std::vector<Missile>& missiles, std::span<Foe> foes, std::uint32_t now_ms) {
    d2d::rules::Rng rng(7);
    d2d::rules::Rng owner_seed(3);
    missiles_update(level, missiles, foes, rng, now_ms, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                    [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {},
                    [&](int) -> d2d::rules::Rng* { return &owner_seed; });
}

// A monster's standing missile of `info` at (4.1, 4.1).
Missile shot(const GameData::MissileInfo& info) {
    Missile missile;
    missile.info = &info;
    missile.x = missile.y = 4.1f;
    missile.born = 0; missile.dies = 4000;
    missile.owner = 7;
    missile.src.no_hit_roll = true;
    missile.src.unblockable = true;
    return missile;
}

// A foe `off` subtiles east of the missile's own (its subtile is 20), with `id`.
Foe foe_off(int off, int id) {
    Foe foe;
    foe.x = (20.5f + float(off)) / 5; foe.y = 4.1f;
    foe.id = id;
    return foe;
}

}  // namespace

// Hit 10 of a monster's missile (FUN_005aa650).
int main() try {
    Level open;
    open.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    open.walk.assign(40 * 40, 0);
    // Hit 10: the unit met first is not its target; it flies on to the one that is. With no target, the first.
    {
        GameData::MissileInfo spirit;
        spirit.hit_func = 10;
        for (const int target : { 5, -1 }) {
            std::array foes{ foe_off(0, -3), foe_off(0, 5) };
            std::vector missiles{ shot(spirit) };
            missiles[0].target_id = target;
            missiles[0].src.elements[0] = { 0, 100, 4, 4, 0, "A2" };
            frame(open, missiles, foes, 40);
            assert(missiles.empty());
            assert(foes[0].damage == (target == 5 ? 0 : 4) && foes[1].damage == (target == 5 ? 4 : 0));
        }
    }
    std::puts("monster missile skill hits: 10 ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
