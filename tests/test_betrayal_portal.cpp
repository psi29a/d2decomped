// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Betrayal of Harrogath's portal retry: a player joining with the quest
// shut and without the Halls of Pain waypoint gets data +0x89 (FUN_0058b990,
// 0x58b9de), and Anya's think opens her portal again in act 5 only
// (FUN_0058bc80; tools/emu/quest_arreat_portal.py checks it in game.exe).

#include <act5/betrayal.hpp>
#include <quest.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::rules;

int main() try {
    constexpr int kAct5 = 4;
    // Done (bit 0) or closed (bit 15), the waypoint missing: state 5, tried again in act 5.
    for (const int bit : { 0, 15 }) {
        QuestBits quest_bits{};
        quest::set(quest_bits, BetrayalQuest::kQuest, bit);
        BetrayalQuest betrayal;
        betrayal.join(quest_bits, false);
        assert(!betrayal.open && betrayal.state == 5 && betrayal.portal_again);
        assert(betrayal.try_portal_again(kAct5));
        for (const int act : { 0, 1, 2, 3 }) assert(!betrayal.try_portal_again(act));
        // With the waypoint: nothing to try.
        BetrayalQuest has_waypoint;
        has_waypoint.join(quest_bits, true);
        assert(has_waypoint.state == 5 && !has_waypoint.portal_again && !has_waypoint.try_portal_again(kAct5));
    }
    // Open (the other branch, 0x58b9ea): the waypoint isn't looked at.
    for (const int bit : { -1, 2, 3 }) {
        QuestBits quest_bits{};
        if (bit >= 0) quest::set(quest_bits, BetrayalQuest::kQuest, bit);
        BetrayalQuest betrayal;
        betrayal.join(quest_bits, false);
        assert(betrayal.open && !betrayal.portal_again && !betrayal.try_portal_again(kAct5));
        assert(betrayal.portal_due == (bit >= 0));
    }
    std::puts("ok");
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_betrayal_portal: %s\n", error.what());
    return 1;
}
