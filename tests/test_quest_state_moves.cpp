// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Record state moves game.exe makes through FUN_00544350: Mephisto's
// death hook (FUN_005bc8b0, 0x5bc8e5) puts the Guardian's record at 6,
// open or not.

#include <monster_ids.hpp>
#include <quests.hpp>
#include <quests_act3.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using d2d::rules::GuardianQuest;
using d2d::rules::QuestBits;
namespace quest = d2d::rules::quest;

int main() try {
    {   // The Guardian: 6 after the kill, whatever it was; Ormus's block 4 line goes, bit 13's block 6 comes.
        const QuestBits bits{};
        GuardianQuest guardian;
        guardian.state = 5;
        assert(!guardian.talk(bits, d2d::rules::monster_ids::kOrmus, 1).empty());
        guardian.mephisto_dead();
        assert(guardian.state == 6);
        assert(guardian.talk(bits, d2d::rules::monster_ids::kOrmus, 1).empty());
        QuestBits took_part{};
        quest::set(took_part, GuardianQuest::kQuest, 13);
        const auto lines = guardian.talk(took_part, d2d::rules::monster_ids::kOrmus, 1);
        assert(lines.size() == 1 && lines[0].string == 658 && !lines[0].greet);
        GuardianQuest closed;
        closed.open = false;
        closed.mephisto_dead();
        assert(closed.state == 6);
    }
    std::puts("OK: Mephisto's death puts the Guardian at 6");
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_state_moves: %s\n", error.what());
    return 1;
}
