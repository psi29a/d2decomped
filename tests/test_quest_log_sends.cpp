// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Which quests' log sends the World makes itself (FUN_00544300's flag-1 sites -> FUN_00544190 -> S->C 0x5d as ev::QuestNews):
// the client reads no send into a change of the View's log for those (rules::quest_log_sent_by_event), and does for the others.

#include <act1/andariel.hpp>
#include <act1/burial_grounds.hpp>
#include <act1/cain.hpp>
#include <act1/den.hpp>
#include <act1/tools.hpp>
#include <act1/tower.hpp>
#include <act2/arcane.hpp>
#include <act2/horadric_staff.hpp>
#include <act2/radament.hpp>
#include <act2/seven_tombs.hpp>
#include <act2/summoner.hpp>
#include <act2/tainted_sun.hpp>
#include <act3/blackened_temple.hpp>
#include <act3/blade.hpp>
#include <act3/golden_bird.hpp>
#include <act3/guardian.hpp>
#include <act3/khalim.hpp>
#include <act3/lam_esen.hpp>
#include <act4/hellforge.hpp>
#include <act4/izual.hpp>
#include <act4/terror.hpp>
#include <act5/betrayal.hpp>
#include <act5/eve.hpp>
#include <act5/prison.hpp>
#include <act5/rescue.hpp>
#include <act5/rite.hpp>
#include <act5/siege.hpp>
#include <quest.hpp>
#include <quest_log.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::rules;

// Checks which quest records the World sends by event, so the View-change stand-in skips them, and whom a send reaches (FUN_00544190).
int main() try {
    {   // Which players a send reaches, by their bits: the oracle's cases (tools/emu/quest_log_sends.py).
        struct OracleCase { int quest; bool bit0, bit13, bit14, bit15, sent; };
        static constexpr OracleCase oracle_cases[]{
#include "quest_log_sends_cases.inc"
        };
        for (const auto& sample : oracle_cases) {
            QuestBits bits{};
            quest::set(bits, sample.quest, 0, sample.bit0);
            quest::set(bits, sample.quest, 13, sample.bit13);
            quest::set(bits, sample.quest, 14, sample.bit14);
            quest::set(bits, sample.quest, 15, sample.bit15);
            assert(quest_log_goes_to(bits, sample.quest) == sample.sent);
        }
    }
    // The records whose `news` the World turns into an event (world/quests/act1.cpp, act2.cpp, act3.cpp, act4.cpp, act5.cpp).
    for (const int quest : { DenQuest::kQuest, BurialQuest::kQuest, ToolsQuest::kQuest, CainQuest::kQuest, TowerQuest::kQuest, AndyQuest::kQuest,
                             RadamentQuest::kQuest, HoradricStaffQuest::kQuest, TaintedSunQuest::kQuest, ArcaneQuest::kQuest, SummonerQuest::kQuest, SevenTombsQuest::kQuest,
                             LamEsenQuest::kQuest, KhalimQuest::kQuest, BladeQuest::kQuest, GoldenBirdQuest::kQuest, BlackenedTempleQuest::kQuest,
                             GuardianQuest::kQuest, IzualQuest::kQuest, HellforgeQuest::kQuest, TerrorQuest::kQuest, SiegeQuest::kQuest, RescueQuest::kQuest,
                             PrisonQuest::kQuest, BetrayalQuest::kQuest, EveQuest::kQuest, RiteQuest::kQuest })
        assert(quest_log_sent_by_event(quest));
    int count = 0;
    for (int quest = 0; quest < 0x30; ++quest) count += quest_log_sent_by_event(quest) ? 1 : 0;
    assert(count == 27);
    // Since 9817e18b, a2q2's pickup-only send is an event; a3q2's pickups (World::item_event) and its talk-close log 1
    // (0x5b804b, KhalimQuest::talk_closed) are too. A4q1's 0x18 and the words with no shown slot read the View's change.
    for (const int quest : { 7, 8, 0xf, 0x10 }) assert(!quest_log_sent_by_event(quest));
    {   // a3q2: Cain's talk closing after 543 (data +1) sends log 1 once; a5q4: Nihlathak's think while the log is under 3.
        QuestBits bits{};
        KhalimQuest khalim;
        khalim.talk_closed(KhalimQuest::kCain);
        assert(!khalim.news);                                                  // nothing told yet
        khalim.said(bits, KhalimQuest::kCain, KhalimQuest::kTells);
        khalim.talk_closed(KhalimQuest::kCain);
        assert(khalim.log == 1 && khalim.news && !khalim.told_pending);
        BetrayalQuest betrayal;
        betrayal.nihlathak_think();
        assert(betrayal.log == 3 && betrayal.news);
        betrayal.news = false;
        betrayal.nihlathak_think();
        assert(!betrayal.news);                                                // once the log is 3
        betrayal.log = 4;
        betrayal.nihlathak_think();
        assert(betrayal.log == 4 && !betrayal.news);
    }
    assert(!quest_log_sent_by_event(0) && !quest_log_sent_by_event(0x17) && !quest_log_sent_by_event(0x18));
    {   // The Forgotten Tower's flag-1 sites (FUN_00594960, FUN_00595010, Q05_TimerNotifyCompletion) raise news; its join doesn't.
        QuestBits bits{};
        TowerQuest joined;
        quest::set(bits, TowerQuest::kQuest, 2);
        joined.join(bits);
        assert(!joined.news && joined.log == 1);
        TowerQuest tower;
        assert(tower.enter(bits, 1, TowerQuest::kTower, 0) && tower.log == 3 && std::exchange(tower.news, false));   // level 20, state 0: log 3
        assert(tower.enter(bits, 1, TowerQuest::kCellar, 0) && tower.log == 2 && std::exchange(tower.news, false));  // cellar 5: log 2
        assert(!tower.enter(bits, 1, TowerQuest::kCellar, 0) && !tower.news);                                          // log 2 already: no send
        tower.state = 5; tower.log_in = 1;
        tower.tick();
        assert(tower.log == 13 && tower.news);                                                                         // the timer: log 0xd
        TowerQuest tome;
        tome.tome_early = true; tome.said(bits, -1, TowerQuest::kTome, 0);
        assert(tome.log == 1 && tome.news);
        assert(TowerQuest::log_goes_to(bits));
        quest::set(bits, TowerQuest::kQuest, 0);
        assert(!TowerQuest::log_goes_to(bits));
    }
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_log_sends: %s\n", error.what());
    return 1;
}
