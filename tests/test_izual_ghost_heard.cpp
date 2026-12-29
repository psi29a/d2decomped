// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Izual's ghost heard (675): FUN_005b39a0 sets data +0x12, without which FUN_005b43f0 never lets him leave.
// Needs no game data.
#include <quests.hpp>
#include <quests_act4.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::rules;

int main() try {
    QuestBits bits{};
    IzualQuest izual;
    izual.state = 4;
    assert(!izual.ghost_told);
    izual.said(bits, IzualQuest::kGhost, IzualQuest::kGhostSpeech, 7);
    assert(izual.ghost_told && quest::bit(bits, IzualQuest::kQuest, 5));
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_izual_ghost_heard: %s\n", error.what());
    return 1;
}
