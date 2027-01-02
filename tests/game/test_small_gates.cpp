// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Two gates of the server's: no more than 10,000 gold a level goes down at once, whatever is carried (FUN_00535510),
// and a game without the expansion answers no bid for a dead hireling (FUN_0054bc00).
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <level.hpp>
#include <protocol.hpp>
#include <test_data.hpp>
#include <world.hpp>
#include <world/events.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <exception>
#include <variant>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    World world(&test.data, -1, -1);
    Level field;
    field.id = 2;
    field.ds1 = d2d::ds1::Map(20, 20, 0, 1);
    field.walk.resize(100 * 100);
    world.level = &field;
    world.fight.enter(&field);
    auto& hero = *world.actor;
    hero.player.x = hero.player.y = 10;
    auto& values = hero.character.stats.values;
    values[d2d::d2s::kLife] = 256;
    values[d2d::d2s::kLevel] = 2;
    values[d2d::d2s::kGold] = 50000;
    world.apply(cmd::DropGold{ 20001 }, 1000);
    assert(values[d2d::d2s::kGold] == 50000);
    world.apply(cmd::DropGold{ 20000 }, 1000);
    assert(values[d2d::d2s::kGold] == 0);            // what's left is over the level's purse: lost whole (FUN_00530ea0)
    values[d2d::d2s::kGold] = 20000;
    world.apply(cmd::DropGold{ 5000 }, 1000);
    assert(values[d2d::d2s::kGold] == 15000);

    const auto answered = [&] {
        hero.events.clear();
        world.apply(cmd::ResurrectMerc{ 0 }, 1000);
        return std::ranges::any_of(hero.events, [](const Event& event) { return std::holds_alternative<ev::TradeResult>(event); });
    };
    hero.character.expansion = true;
    assert(answered());
    hero.character.expansion = false;
    assert(!answered());
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_small_gates: %s\n", error.what());
    return 1;
}
