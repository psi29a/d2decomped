// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The quest log a View carries is what the client has been sent (its 0x7bf380), not worked out
// again each frame: what the join sent (FUN_00546270: of the +0xd4s only a2q3's and a5q4's send,
// rules::join_log_sends; the Den's LAB_00590690 writes its record's log, no send), then only a 0x5d
// (ev::QuestNews) that FUN_00544190's act test lets through. A record's log moving with no send leaves
// it; a new game takes the join's again. No game data.
#include <act1/den.hpp>
#include <act2/radament.hpp>
#include <act2/tainted_sun.hpp>
#include <gamedata.hpp>
#include <quest.hpp>
#include <quest_log.hpp>
#include <world.hpp>
#include <world/events.hpp>
#include <world/view.hpp>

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
    // The first View is the join's: the Den's join sent nothing, so 0 whatever its record's log.
    const auto joined = world.view().quest_log[std::size_t(DenQuest::kQuest)];
    assert(joined == 0);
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
    // The two +0xd4s that send: a2q3 (quest 11) bit 2 without 0 / 1, log 1 (FUN_0059a350); a5q4 (quest 38), its
    // record open and bit 1 clear, log 2 with bit 3 else 1 with bit 2 (FUN_0058b990). A done one doesn't reach them.
    QuestBits bits{};
    quest::set(bits, TaintedSunQuest::kQuest, 2);
    quest::set(bits, TaintedSunQuest::kQuest, 4);                     // its record's own log 2: the send was 1
    quest::set(bits, 0x26, 3);
    auto sent = join_log_sends(bits, true);
    assert(sent[TaintedSunQuest::kQuest] == 1 && sent[0x26] == 2 && sent[DenQuest::kQuest] == 0);
    assert(join_log_sends(bits, false)[0x26] == 0);                     // a5q4's record shut
    quest::set(bits, 0x26, 1);
    quest::set(bits, TaintedSunQuest::kQuest, 0);
    sent = join_log_sends(bits, true);
    assert(sent[TaintedSunQuest::kQuest] == 0 && sent[0x26] == 0);
    std::puts("OK: the quest log is what was sent");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_log_as_sent: %s\n", error.what());
    return 1;
}
