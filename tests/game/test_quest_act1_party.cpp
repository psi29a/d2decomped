// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Act 1's quests where the Forgotten Tower's, the Sisters' and Charsi's
// records reach past the player at hand: three players in a World, as
// game.exe's own functions answer (tools/emu/quest_act1_events.py and
// quest_act1_talk.py hold the random cases). No game data.
#include <level.hpp>
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <quest_case.hpp>
#include <quest_party.hpp>
#include <quests.hpp>
#include <world.hpp>

#include <cstddef>
#include <cstdio>
#include <exception>

using namespace d2d::game;
namespace rules = d2d::rules;
using d2d::test::QuestParty;

namespace {
int failures = 0;
void check(bool held, const char* what) {
    if (held) return;
    std::fprintf(stderr, "FAIL: %s\n", what);
    ++failures;
}
// Whether each of the three has bit `bit` of the party's quest.
bool all_have(QuestParty& party, int bit) {
    return (party.word(0) >> bit & 1) != 0 && (party.word(1) >> bit & 1) != 0 && (party.word(2) >> bit & 1) != 0;
}
}  // namespace

int main() try {
    {   // A closed Tower record (+9 clear): no level moves it or is told of (FUN_00595010), no talk (FUN_00594c50), and the chain goes past it (FUN_00595240).
        rules::TowerQuest tower;
        tower.active = false;
        rules::QuestBits bits{};
        check(!tower.enter(bits, 1, rules::TowerQuest::kTower, 1) && tower.state == 0 && tower.log == 0 && !tower.news, "closed Tower: entering it");
        check(!tower.enter(bits, 6, rules::TowerQuest::kCellar, 1) && tower.state == 0 && tower.log == 0 && !tower.news, "closed Tower: cellar 5");
        tower.due.add(1);
        check(tower.talk(bits, rules::monster_ids::kAkara, 1).empty(), "closed Tower: no talk");
        check(tower.chain(), "closed Tower: the chain goes on");
    }
    {   // The Countess's "!" (FUN_005952c0): every NPC asked but Warriv and Gheed.
        rules::TowerQuest tower;
        tower.due.add(1);
        const rules::QuestBits bits{};
        check(tower.alert(bits, rules::monster_ids::kFlavie, 1), "Tower balloon over Flavie");
        check(!tower.alert(bits, rules::monster_ids::kWarriv, 1) && !tower.alert(bits, rules::monster_ids::kGheed, 1), "none over Warriv or Gheed");
    }
    std::printf("%d failed\n", failures);
    return failures ? 1 : 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
