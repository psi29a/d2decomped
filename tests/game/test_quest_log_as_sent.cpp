// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The quest log a View carries is what the client has been sent (its 0x7bf380), not worked out
// again each frame: the join's states (FUN_00546270), then only a 0x5d (ev::QuestNews) that
// FUN_00544190's act test lets through. A record's log moving with no send leaves it; a new game
// takes the join's again. No game data.
#include <gamedata.hpp>
#include <quests.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;
using namespace d2d::rules;

int main() try {
    GameData data;
    World world(&data, -1, -1);
    assert(world.act() == 0);
    world.den.state = 3;
    world.den.log = 2;
    // The first View is the join's: the record's log as it stands.
    const auto joined = world.view().quest_log[std::size_t(DenQuest::kQuest)];
    assert(joined != 0);
    // The record moves on with no send (a flag-0 site): the client's log stays.
    world.den.log = 1;
    assert(world.view().quest_log[std::size_t(DenQuest::kQuest)] == joined);
    // A 0x5d sends it: the event's state byte.
    world.actor->events.push_back(ev::QuestNews{ DenQuest::kQuest, 1 });
    assert(world.view().quest_log[std::size_t(DenQuest::kQuest)] == 1);
    world.actor->events.clear();
    assert(world.view().quest_log[std::size_t(DenQuest::kQuest)] == 1);
    // Another act's record isn't sent here (FUN_00544190: the record's +8 act against the player's).
    world.actor->events.push_back(ev::QuestNews{ RadamentQuest::kQuest, 3 });
    assert(world.view().quest_log[std::size_t(RadamentQuest::kQuest)] == 0);
    world.actor->events.clear();
    // A new game: the join's states again.
    world.den.log = 2;
    world.take_character(world.actor->character);
    assert(world.view().quest_log[std::size_t(DenQuest::kQuest)] == joined);
    std::puts("OK: the quest log is what was sent");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_log_as_sent: %s\n", error.what());
    return 1;
}
