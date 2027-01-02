// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Act 1's quests where the Forgotten Tower's, the Sisters' and Charsi's
// records reach past the player at hand: three players in a World, as
// game.exe's own functions answer (tools/emu/quest_act1_events.py and
// quest_act1_talk.py hold the random cases). No game data.
#include <act1/andariel.hpp>
#include <act1/tools.hpp>
#include <act1/tower.hpp>
#include <d2s_items.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <object_ids.hpp>
#include <protocol.hpp>
#include <quest.hpp>
#include <quest_party.hpp>
#include <world.hpp>

#include <cstdio>
#include <exception>

using namespace d2d::game;
namespace rules = d2d::rules;
using d2d::test::QuestParty;

namespace {
int failures = 0;
// Count and name a claim that does not hold.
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

// Each closed-record and every-player claim, with three players.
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
    {   // Into the Catacombs (FUN_00596010): every player is marked; a closed record stays; out of town ends Warriv's payee.
        QuestParty party(rules::AndyQuest::kQuest, { 34, 1, 1 });
        auto& world = party.world;
        Level from{};
        from.id = 33;
        world.andy.state = 2;
        world.act1_enter(from, party.levels[0]);
        check(world.andy.state == 3 && all_have(party, 3), "into the Catacombs: every player marked");
        rules::AndyQuest closed;
        closed.active = false;
        rules::QuestBits bits{};
        closed.enter(bits, 33, 34, 1);
        check(closed.state == 0 && closed.log == 0, "a closed record doesn't move in the Catacombs");
        rules::AndyQuest paid;
        paid.rewarded.add(1);
        paid.enter(bits, rules::level_ids::kRogueEncampment, 2, 1);
        check(!paid.rewarded.has(1), "out of town: off the paid list");
    }
    {   // Cain gives Sisters to the Slaughter (string 166, FUN_00595c60): every player is marked.
        QuestParty party(rules::AndyQuest::kQuest, { 1, 1, 1 });
        party.world.andy.state = 1;
        party.world.act1_said(rules::monster_ids::kCampCain, 166);
        check(party.world.andy.state == 2 && all_have(party, 2), "Cain's 166: every player marked");
    }
    {   // The Moldy Tome read (FUN_00594e70, FUN_00594960): every player is marked.
        QuestParty party(rules::TowerQuest::kQuest, { 4, 4, 4 });
        auto& world = party.world;
        party.levels[0].npcs.emplace_back().operate_fn = rules::operate_fn::kMoldyTome;
        world.apply(cmd::QuestMessage{ .npc = 0, .string = rules::TowerQuest::kTome }, 1000);
        check(world.tower.log == 1 && all_have(party, 2), "the Moldy Tome: every player marked");
    }
    {   // The malus stand with the state at 4 already (FUN_00591ac0): the others aren't marked again.
        QuestParty party(rules::ToolsQuest::kQuest, { 28, 28, 28 });
        auto& world = party.world;
        party.levels[0].npcs.emplace_back().operate_fn = rules::ToolsQuest::kStand;
        party.players[0]->character.stats.values[d2d::d2s::kLevel] = 8;
        world.tools.state = 4;
        world.malus_stand(0, 1000);
        check(world.tools.dropped && party.word(1) == 0 && party.word(2) == 0, "the stand at state 4: no one else marked");
    }
    {   // Out of town with Tools of the Trade given (LAB_00591810): every player is marked.
        QuestParty party(rules::ToolsQuest::kQuest, { 2, 1, 1 });
        auto& world = party.world;
        Level from{};
        from.id = rules::level_ids::kRogueEncampment;
        world.tools.state = 2;
        world.act1_enter(from, party.levels[0]);
        check(world.tools.state == 3 && all_have(party, 3), "out of town for the malus: every player marked");
    }
    std::printf("%d failed\n", failures);
    return failures ? 1 : 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
