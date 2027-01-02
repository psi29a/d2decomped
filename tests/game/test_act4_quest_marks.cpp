// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Tyrael's 670 (The Fallen Angel) and 681 (Terror's End) mark every player in the game, on any level, not
// only the one who spoke: FUN_005b39a0 and FUN_005b4670 run FUN_005537d0 with LAB_005b3860 / LAB_005b4560.
// Made-up rows (test_data.hpp).

#include <act4/izual.hpp>
#include <act4/terror.hpp>
#include <character.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <quest.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    Character character;
    character.character_class = 0;
    character.name = "Loner";
    World world(&test.data, -1, -1);
    Level fortress, plains;
    fortress.id = d2d::rules::level_ids::kPandemoniumFortress;
    plains.id = d2d::rules::level_ids::kRiverOfFlame;
    fortress.ds1 = plains.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    world.level = &fortress;
    world.actor->character = character;
    auto& partner = world.join(character, true);                     // the second player, on another level
    world.split_levels = true;
    world.lead().on_level = &fortress;
    partner.on_level = &plains;
    auto away = std::move(world.players.back());
    world.players.pop_back();
    world.elsewhere.push_back(away.get());
    world.act_as(world.lead());
    const auto has = [](const Fight::Hero& hero, int quest) {
        return d2d::rules::quest::bit(hero.character.header.quests[std::size_t(hero.character.header.active_difficulty())], quest, 2);
    };

    world.izual.state = 1;
    world.act4_said(d2d::rules::IzualQuest::kTyrael, d2d::rules::IzualQuest::kTold);
    assert(world.izual.state == 2);
    assert(has(world.lead(), d2d::rules::IzualQuest::kQuest));
    assert(has(*away, d2d::rules::IzualQuest::kQuest));

    world.terror.state = 1;
    world.act4_said(d2d::rules::TerrorQuest::kTyrael, d2d::rules::TerrorQuest::kTold);
    assert(world.terror.state == 2);
    assert(has(world.lead(), d2d::rules::TerrorQuest::kQuest));
    assert(has(*away, d2d::rules::TerrorQuest::kQuest));
    assert(world.actor == &world.lead());
    world.elsewhere.clear();
    std::puts("Tyrael's 670 and 681 mark the partner too");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_act4_quest_marks: %s\n", error.what());
    return 1;
}
