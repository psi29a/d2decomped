// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A charging monster's copies (FUN_004d8520) trail the way it runs: World::view aims them along the point of
// Monster::steps it is on. No game data.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    GameData data;
    data.monsters.types.resize(1);
    Level field;
    field.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    field.walk.assign(std::size_t(16 * 5) * std::size_t(16 * 5), 0);
    World world(&data, -1, -1);
    world.level = &field;
    world.fight.mon_level = &field;
    world.actor->player.x = 4.5f;
    world.actor->player.y = 4.5f;
    auto& charger = world.fight.monsters.emplace_back();
    charger.id = 1;
    charger.type = 0;
    charger.hit_points = charger.stats.hit_points = 100;
    charger.unit.x = 6.1f;                                       // subtile 30, 30
    charger.unit.y = 6.1f;
    charger.unit.walking = true;
    charger.charging = 1;
    charger.steps = { { 40, 30 }, { 40, 50 } };
    const auto rush = [&](int step) {
        world.fight.monsters.front().step = step;
        const auto view = world.view();
        assert(view.monsters.size() == 1);
        const auto& seen = view.monsters.front().unit.rush;
        std::printf("step %d: kind %d, way %d,%d\n", step, int(seen.kind), int(seen.way_x), int(seen.way_y));
        return seen;
    };
    const auto first = rush(0), second = rush(1), past = rush(2);
    assert(first.kind == Rush::charge && first.way_x == 32 && first.way_y == 0);
    assert(second.kind == Rush::charge && second.way_x > 0 && second.way_y > second.way_x);
    assert(past.kind != Rush::charge);                           // the way's done: none to trail
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_charge_view: %s\n", error.what());
    return 1;
}
