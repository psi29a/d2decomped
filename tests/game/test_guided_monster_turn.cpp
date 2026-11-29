// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A monster's guided missile (missile do 7, FUN_005ae780: its Bone Spirit) turns to its foe BEFORE that frame's step:
// FUN_00649970 re-aims the path, then FUN_005ae780 runs the step FUN_005ae1f0 (0x5ae879, 0x5ae886). So on a turning
// frame it already moves toward the foe, not on along its old line. No game data.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <missile_flight.hpp>
#include <rules.hpp>

#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

using namespace d2d::game;

int main() try {
    GameData::MissileInfo spirit;
    spirit.srv_do = 7;
    spirit.param1 = 5;
    spirit.max_vel = 12;
    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);         // 80 x 80 subtiles, nothing blocked
    open.walk.assign(80 * 80, 0);
    Missile missile;
    missile.info = &spirit;
    missile.x = missile.y = 4.1f;
    missile.velocity_x = 0.5f;                       // east
    missile.aim_at = std::pair{ 9.1f, 4.1f };
    missile.born = 0;
    missile.dies = 128 * 40;                         // Range 128: it turns when 125, 120 ... frames are left
    missile.owner = 1;
    missile.target = 0;
    std::vector<Missile> missiles;
    missiles.push_back(std::move(missile));
    std::array<Foe, 1> foes{};
    foes[0].x = 7.1f;
    foes[0].y = 6.1f;                                // 15 and 10 subtiles off: 20, in reach of a turn
    d2d::rules::Rng rng(7);
    const auto step = [&](std::uint32_t now_ms) {
        missiles_update(open, missiles, foes, rng, now_ms, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                        [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {});
        assert(missiles.size() == 1);
        return std::pair{ missiles[0].x, missiles[0].y };
    };
    const auto [before_x, before_y] = step(2 * 40);              // age 2, 126 left: it flies on east (its flight launched)
    const auto [after_x, after_y] = step(3 * 40);              // age 3, 125 left (a monster's first run is at age 0): it turns, then steps
    assert(std::abs(before_y - 4.1f) < 1e-4f);             // east until then
    const float moved_x = after_x - before_x, moved_y = after_y - before_y, to_x = foes[0].x - before_x, to_y = foes[0].y - before_y;
    assert(moved_y > 0 && std::abs(moved_x * to_y - moved_y * to_x) / std::hypot(moved_x, moved_y) / std::hypot(to_x, to_y) < 0.05f);
    // A row whose Range is a multiple of Param1 turns on its first frame, its flight's launch (no stock row: 128).
    missiles.clear();
    Missile first;
    first.info = &spirit;
    first.x = first.y = 4.1f;
    first.velocity_x = 0.5f;
    first.aim_at = std::pair{ 9.1f, 4.1f };
    first.born = 0;
    first.dies = 125 * 40;
    first.owner = 1;
    first.target = 0;
    missiles.push_back(std::move(first));
    const auto [launched_x, launched_y] = step(0);
    assert(launched_y > 4.1f && std::abs((launched_x - 4.1f) * (foes[0].y - 4.1f) - (launched_y - 4.1f) * (foes[0].x - 4.1f)) < 0.05f);
    std::puts("OK: a monster's guided missile turns to its foe before that frame's step (FUN_005ae780)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_guided_monster_turn: %s\n", error.what());
    return 1;
}
