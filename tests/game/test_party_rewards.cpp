// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Who a kill's reward reaches by party. A killer in no party takes the experience however far off
// (FUN_0057e990: FUN_00554630 -1 goes to FUN_0057e510, no distance check), and a player near the dead
// but in no party with them takes none. Made-up rows (test_data.hpp): the rule, not the game's numbers.

#include <ai/units.hpp>
#include <character.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    test.monster(1, "rotter");
    test.data.exp_next = { 500, 1500, 3750 };
    test.data.exp_ratio = { 1024, 1024, 1024 };
    Character character;
    character.character_class = 0;
    character.name = "Loner";
    character.stats.values[d2d::d2s::kLevel] = 1;
    character.stats.values[d2d::d2s::kLife] = character.stats.values[d2d::d2s::kMaxLife] = std::int64_t(50) << 8;

    {   // The experience: a killer in no party, 200 subtiles off, takes it all; the player beside the dead, none.
        World world(&test.data, -1, -1);
        Level open;
        open.ds1 = d2d::ds1::Map(32, 32, 1, 1);
        open.walk.assign(160 * 160, 0);
        world.level = &open;
        world.fight.enter(&open);
        world.actor->character = character;
        auto& second = world.join(character, true);
        auto& lead = world.lead();
        lead.party = second.party = -1;
        world.fight.monsters.clear();
        Monster rotter;
        rotter.type = 1; rotter.id = 0x700;
        rotter.unit.x = 20.f; rotter.unit.y = 20.f;
        rotter.hit_points = 0; rotter.stats.hit_points = 100; rotter.stats.level = 1; rotter.stats.exp = 100;
        world.fight.monsters.push_back(rotter);
        lead.player.x = 60; lead.player.y = 20;                          // 40 tiles: past the party's 80 subtiles
        second.player.x = 20.5f; second.player.y = 20;
        const auto exp_of = [](const Fight::Hero& hero) { return hero.character.stats.values[d2d::d2s::kExp]; };
        const auto lead_before = exp_of(lead), second_before = exp_of(second);
        world.act_as(lead);
        world.fight.killed(0, 40000);
        assert(exp_of(lead) > lead_before && exp_of(second) == second_before);
        std::printf("the killer in no party: +%lld experience from 40 tiles off, none to the player beside it\n",
                    static_cast<long long>(exp_of(lead) - lead_before));
    }
    std::puts("test_party_rewards: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_party_rewards: %s\n", error.what());
    return 1;
}
