// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A quest monster dies in the tick its player leaves the level by a portal: the kill's hooks read the level it died on, as
// game.exe's run at the death (Duriel's FUN_0059d050 -> FUN_0059cfb0 takes the players in the Lair).

#include <act2/seven_tombs.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <quest.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>
#include <numeric>

using namespace d2d::game;

namespace {

Level& open_ground(GameData& data, int level_id) {
    constexpr int kCells = 40;
    auto& level = *(data.levels[level_id] = std::make_unique<Level>());
    level.id = level_id;
    level.ds1 = d2d::ds1::Map(kCells, kCells, 0, 0);
    level.walk.assign(std::size_t(kCells) * 5 * kCells * 5, 0);
    return level;
}

}  // namespace

int main() try {
    using Tombs = d2d::rules::SevenTombsQuest;
    d2d::test::TestData made;
    made.monster(Tombs::kDuriel, "duriel");
    auto& data = made.data;
    data.mon_bin.resize(1000);
    std::iota(data.mon_bin.begin(), data.mon_bin.end(), 0);
    const auto& town = open_ground(data, d2d::rules::level_ids::kActTowns[1]);
    const auto& lair = open_ground(data, Tombs::kLair);

    World world(&data, -1, -1);
    world.level = &lair;
    world.tombs.lair_open = true;
    auto& hero = *world.actor;
    hero.character.stats.values[d2d::d2s::kLife] = hero.character.stats.values[d2d::d2s::kMaxLife] = 100 << 8;
    hero.player.x = hero.player.y = 10;
    world.portal[hero.portal_pair] = { &lair, 10, 10, 0 };
    world.portal[hero.portal_pair + 1] = { &town, 20, 20, 0 };
    hero.take_portal = int(hero.portal_pair);
    world.fight.kills.push_back({ .type = Tombs::kDuriel, .x = 10, .y = 10, .level = lair.id, .killer = hero.id });
    constexpr std::uint32_t kNow = 10000;
    world.tick({}, kNow, kNow - kTickMs);
    if (world.level != &town) { std::puts("the portal wasn't taken"); return 1; }
    if (!d2d::rules::quest::bit(world.quests(), Tombs::kQuest, 5)) { std::puts("Duriel's kill was lost"); return 1; }
    std::puts("OK: a kill counts in the tick its player leaves the level");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
