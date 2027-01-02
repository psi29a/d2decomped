// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Two record state moves game.exe makes through FUN_00544350: Mephisto's
// death hook (FUN_005bc8b0, 0x5bc8e5) puts the Guardian's record at 6,
// open or not; the Hellforge used at mode 0 without the soulstone
// (FUN_005b5c10, 0x5b5eac) moves an open record from 0 to 1.

#include <act3/guardian.hpp>
#include <act4/hellforge.hpp>
#include <monster_ids.hpp>
#include <quest.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using d2d::rules::GuardianQuest;
using d2d::rules::HellforgeQuest;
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
    {   // The Hellforge at mode 0 without the soulstone: 0 -> 1 when open, Cain's "!" with it.
        QuestBits bits{};
        HellforgeQuest forge;
        forge.open = true;
        assert(!forge.alert(bits, HellforgeQuest::kCain));
        const auto struck = forge.operate(bits, false, false);
        assert(forge.state == 1 && forge.forge_mode == 0 && !struck.takes_stone && !struck.done);
        assert(forge.alert(bits, HellforgeQuest::kCain));
        forge.state = 2;
        forge.operate(bits, false, false);
        assert(forge.state == 2);                         // only from 0
        HellforgeQuest shut;
        shut.open = false;
        shut.operate(bits, false, false);
        assert(shut.state == 0);                          // +9 clear: no move
        HellforgeQuest due;
        due.open = true;
        quest::set(bits, HellforgeQuest::kQuest, 1);
        due.operate(bits, false, false);
        assert(due.state == 0);                           // the reward due: refused before the mode
        HellforgeQuest with_stone;
        with_stone.open = true;
        QuestBits fresh{};
        const auto set_in = with_stone.operate(fresh, true, false);
        assert(set_in.takes_stone && with_stone.forge_mode == 2 && with_stone.state == 0);
    }
    std::puts("OK: Mephisto's death puts the Guardian at 6; the bare Hellforge opens its record");
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_state_moves: %s\n", error.what());
    return 1;
}
