// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A monster's drains through Fight::hurt_side, with no game data: FUN_0057c420 heals the striker by what its
// mana drain took (rules::drain_hit, tests/test_monster_drain.cpp has game.exe's numbers), FUN_0057aa60 leaves no
// mana under a point, and a record after the one that killed the target heals nobody (FUN_0057c6c0 tests the
// target alive first, 0x57c77f).

#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::game;

namespace {

constexpr std::uint32_t kNow = 80000;

std::size_t add_striker(Fight& fight, int id) {
    auto& striker = fight.monsters.emplace_back();
    striker.id = id;
    striker.stats.hit_points = 5000;
    striker.hit_points = 1;
    return fight.monsters.size() - 1;
}

}   // namespace

int main() try {
    using namespace d2d::d2s;
    d2d::test::TestData test;
    World world(&test.data, -1, -1);
    Level area;
    area.id = d2d::rules::level_ids::kBloodMoor;
    area.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    area.walk.assign(80 * 80, 0);
    world.level = &area;
    auto& fight = world.fight;
    fight.enter(&area);
    auto& values = world.actor->character.stats.values;
    values[kMaxLife] = values[kLife] = 100 << 8;

    // 3,000 of the player's 2,000 mana: all 2,000 come off, and back to the striker as life, up to its max.
    {
        const std::size_t index = add_striker(fight, 500);
        values[kMana] = 2000 << 8;
        std::array<Foe, 2> side{};
        auto& blow = side[0].blows.emplace_back();
        blow.striker = 500; blow.mana_drain_fine = 3000 << 8;
        side[0].mana_burn = blow.mana_drain_fine;
        fight.hurt_side(side, kNow);
        const auto& healed = fight.monsters[index];
        assert(values[kMana] == 0 && healed.life_fine() == std::min(256 + (2000 << 8), healed.max_life_fine()));
    }
    // The first record takes all 100 life; the second's mana drain then heals nobody.
    {
        const std::size_t first = add_striker(fight, 501), second = add_striker(fight, 502);
        values[kMana] = 50 << 8;
        std::array<Foe, 2> side{};
        auto& killing = side[0].blows.emplace_back();
        killing.striker = 501; killing.damage = 200;
        auto& late = side[0].blows.emplace_back();
        late.striker = 502; late.mana_drain_fine = 5 << 8;
        side[0].mana_burn = late.mana_drain_fine;
        side[0].damage = 200;
        fight.hurt_side(side, kNow + 40);
        assert(fight.monsters[first].life_fine() == 256 && fight.monsters[second].life_fine() == 256);
    }
    std::puts("drain heal: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_drain_heal: %s\n", error.what());
    return 1;
}
