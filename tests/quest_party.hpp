// SPDX-License-Identifier: GPL-3.0-or-later
// Three players in one World, each on a level of the case's choosing (those on
// the same level share it), for the quest_*_steps tests. Made-up data.
#pragma once

#include <character.hpp>
#include <ds1.hpp>
#include <level.hpp>
#include <quest_case.hpp>
#include <quests.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cstddef>

namespace d2d::test {

struct QuestParty {
    TestData test;
    std::array<game::Level, 3> levels{};
    game::World world{ &test.data, -1, -1 };
    std::array<game::World::Player*, 3> players{};
    int quest;
    QuestParty(int quest_word, const std::array<int, 3>& level_ids) : quest(quest_word) {
        for (std::size_t index = 0; index < levels.size(); ++index) {
            levels[index].id = level_ids[index];
            levels[index].ds1 = d2d::ds1::Map(20, 20, 1, 1);
            levels[index].walk.assign(std::size_t(100 * 100), 0);
        }
        world.level = levels.data();
        world.fight.enter(levels.data());
        world.loot.ground_level = levels.data();   // what drops there lies in loot.ground
        players[0] = &world.lead();
        for (std::size_t index = 1; index < players.size(); ++index) {
            game::Character joining;
            joining.name = "Joiner";
            players[index] = &world.join(joining, true);
        }
        world.split_levels = true;
        for (std::size_t index = 0; index < players.size(); ++index) {
            std::size_t shared = 0;
            while (level_ids[shared] != level_ids[index]) ++shared;
            players[index]->on_level = &levels[shared];
        }
        lead();
    }
    void lead() { world.act_as(*players[0]); }
    // Player `index`'s flags of the quest, and their party (-1 none).
    void set(std::size_t index, int word, int party) {
        world.act_as(*players[index]);
        set_quest_word(world.quests(), quest, word);
        players[index]->party = party;
        lead();
    }
    int word(std::size_t index) {
        world.act_as(*players[index]);
        const int found = quest_word(world.quests(), quest);
        lead();
        return found;
    }
};

}  // namespace d2d::test
