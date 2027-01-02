// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The Den of Evil through a game: Akara gives it, the Den's cleared, she
// rewards once; a later game picks the state up from the flags.
#include <act1/andariel.hpp>
#include <act1/burial_grounds.hpp>
#include <act1/cain.hpp>
#include <act1/chain.hpp>
#include <act1/den.hpp>
#include <act1/tools.hpp>
#include <act1/tower.hpp>
#include <act2/arcane.hpp>
#include <act2/horadric_staff.hpp>
#include <act2/opening.hpp>
#include <act2/palace_spots.hpp>
#include <act2/radament.hpp>
#include <act2/seven_tombs.hpp>
#include <act2/summoner.hpp>
#include <act2/tainted_sun.hpp>
#include <act4/hellforge.hpp>
#include <act4/izual.hpp>
#include <act5/rescue.hpp>
#include <act5/rite.hpp>
#include <act5/shared.hpp>
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <quest.hpp>
#include <quest_log.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

using namespace d2d::rules;

int main() try {
    QuestBits quest_bits{};
    DenQuest den;
    auto akara = [&] { return den.talk(quest_bits, 148); };

    assert(den.alert(quest_bits, 148) && !den.alert(quest_bits, 150));
    // Not given: Akara greets with it; the others say nothing.
    assert(akara().size() == 1 && akara()[0].string == 64 && akara()[0].greet);
    assert(den.talk(quest_bits, 150).empty());
    assert(!den.said(quest_bits, 148, 64) && den.state == 2 && quest::bit(quest_bits, 1, 2));
    assert(den.talk(quest_bits, 150).size() == 1 && den.talk(quest_bits, 150)[0].string == 66 && !den.talk(quest_bits, 150)[0].greet);

    // Into the Den: bit 4; the others' early-return topics.
    den.enter_den(quest_bits);
    assert(den.state == 3 && quest::bit(quest_bits, 1, 4) && !quest::bit(quest_bits, 1, 3));
    assert(akara()[0].string == 71 && !akara()[0].greet);

    // A new game from these flags: back in the Den's state.
    DenQuest again;
    again.join(quest_bits);
    assert(again.state == 3 && again.log == 2);

    den.took_part(1);                                                                  // player 1 killed one
    assert(den.killed(9, true) == DenQuest::Kill::none && den.log == 2);
    assert(den.killed(5, true) == DenQuest::Kill::few && den.log == 4);                    // "Monsters remaining"
    assert(den.killed(0, false) == DenQuest::Kill::none && den.state < 4);               // a Den room not populated yet: nothing
    assert(den.killed(7, false) == DenQuest::Kill::few && den.state < 4);                // log 4, a monster back up: the count resent

    assert(den.killed(0, true) == DenQuest::Kill::cleared && den.state == 4);
    QuestBits bystander{};                                                             // player 2 killed none: cleared by someone else
    assert(DenQuest::credit(quest_bits, den.participants.has(1)) && !DenQuest::credit(bystander, den.participants.has(2)));
    assert(quest::bit(quest_bits, 1, 1) && quest::bit(quest_bits, 1, 13) && den.killed(0, true) == DenQuest::Kill::none);
    assert(quest::bit(bystander, 1, 14) && !quest::bit(bystander, 1, 1));

    // Akara's reward, once.
    assert(akara().size() == 1 && akara()[0].string == 76 && akara()[0].greet);
    assert(den.talk(quest_bits, 147)[0].string == 79);
    assert(den.said(quest_bits, 148, 76) && quest::bit(quest_bits, 1, 0) && !quest::bit(quest_bits, 1, 1) && !quest::bit(quest_bits, 1, 4));
    assert(quest::bit(quest_bits, 41, 1) && quest::bit(quest_bits, 41, 13));
    assert(!den.said(quest_bits, 148, 76) && akara().empty() && !den.alert(quest_bits, 148));

    // Cleared without talking to her first: still her reward.
    QuestBits other_bits{};
    DenQuest other_den;
    other_den.enter_den(other_bits);
    assert(other_den.killed(0, true) == DenQuest::Kill::cleared && DenQuest::credit(other_bits, true) && other_den.talk(other_bits, 148)[0].string == 76);

    {   // Tools of the Trade: a party member's share of the malus coming back (0x591430): clvl 8+, not done or due.
        QuestBits low{}, high{}, done{};
        quest::set(done, ToolsQuest::kQuest, 0);
        ToolsQuest::party_credit(low, 7); ToolsQuest::party_credit(high, 8); ToolsQuest::party_credit(done, 30);
        assert(!quest::bit(low, 3, 1) && quest::bit(high, 3, 13) && quest::bit(high, 3, 1) && !quest::bit(done, 3, 13));
    }
    // Sisters to the Slaughter: available 21 quest steps after the chain reaches it (a
    // 0x14-tick timer: due < count, FUN_00543e10); Cain gives it; the Catacombs;
    // Andariel's kill (her 1-tick timer runs every 2 steps: portal at its 10, step 18;
    // log 3 at its 12, step 22);
    // Warriv's reward, once.
    QuestBits andy_bits{};
    AndyQuest andy;
    andy.tick();
    assert(andy.start_in == 0 && andy.state == 0);                                   // no timer till the chain
    andy.chain();
    for (int i = 0; i < 20; ++i) andy.tick();
    assert(andy.state == 0 && andy.talk(andy_bits, AndyQuest::kCain, 1).empty());
    andy.tick();
    assert(andy.state == 1 && andy.alert(andy_bits, AndyQuest::kCain, 1) && andy.talk(andy_bits, AndyQuest::kCain, 1)[0].string == 166);
    andy.said(andy_bits, AndyQuest::kCain, 166, 1);
    andy.talk_closed(AndyQuest::kCain);
    assert(andy.state == 2 && andy.log == 1 && quest::bit(andy_bits, 6, 2) && andy.talk(andy_bits, AndyQuest::kWarriv, 1)[0].string == 171);
    andy.enter(andy_bits, 1, 2);
    assert(andy.state == 3 && quest::bit(andy_bits, 6, 3) && andy.talk(andy_bits, AndyQuest::kWarriv, 1)[0].string == 177);
    andy.enter(andy_bits, 36, d2d::rules::level_ids::kCatacombsLevel4);
    assert(andy.log == 2 && quest::bit(andy_bits, 6, 4));                     // Catacombs 4 under log 2: log 2 (0x596058), bit 4
    {   // Another Catacombs level with log 0: log 1 (0x596087), bit 3; then Catacombs 4: log 2.
        QuestBits early_bits{};
        AndyQuest early;
        early.state = 2;
        early.enter(early_bits, 33, 34);
        assert(early.state == 3 && early.log == 1 && quest::bit(early_bits, 6, 3));
        early.enter(early_bits, 34, d2d::rules::level_ids::kCatacombsLevel4);
        assert(early.log == 2);
    }
    andy.in_lair(andy_bits, 1);
    assert(andy.killed(andy_bits) && andy.state == 4 && quest::bit(andy_bits, 6, 1) && quest::bit(andy_bits, 6, 13) && andy.cain.has(1) && !andy.cain.has(2));
    assert(!andy.killed(andy_bits));                                            // no second drop
    int portal_tick = 0;
    for (int step = 1; step <= 22; ++step) if (andy.tick()) portal_tick = step;
    assert(portal_tick == 18 && andy.log == 3 && andy.after_kill == 0);
    {   // A game whose first join had it done (+9 clear): her timer never runs, no portal (0x59678f).
        QuestBits done_bits{};
        quest::set(done_bits, AndyQuest::kQuest, 0);
        AndyQuest done;
        done.join(done_bits);
        const bool quest_kill = done.killed(done_bits);
        assert(!done.active && !quest_kill && done.after_kill == 1);                   // +0x192 set all the same
        int portals = 0;
        for (int step = 1; step <= 22; ++step) portals += done.tick();
        assert(portals == 0 && done.log == 0);
    }
    assert(andy.alert(andy_bits, AndyQuest::kWarriv, 1) && andy.talk(andy_bits, AndyQuest::kWarriv, 1)[0].string == 183 && andy.talk(andy_bits, AndyQuest::kWarriv, 1)[0].greet);
    assert(andy.talk(andy_bits, AndyQuest::kCain, 1)[0].string == 184 && andy.talk(andy_bits, monster_ids::kCharsi, 1)[0].string == 180);
    assert(andy.said(andy_bits, AndyQuest::kWarriv, 183, 1) && quest::bit(andy_bits, 6, 0) && !quest::bit(andy_bits, 6, 1) && andy.state == 5 && andy.log == 0xd);
    assert(!andy.said(andy_bits, AndyQuest::kWarriv, 183, 1) && !andy.alert(andy_bits, AndyQuest::kWarriv, 1));

    // Sisters' Burial Grounds: open once the Den's done; Kashya gives it
    // (the log waits for the talk to close); the Burial Grounds; Blood
    // Raven's kill (log 3 at tick 15); Kashya's reward, once.
    QuestBits burial_bits{};
    BurialQuest burial;
    burial.join(burial_bits);
    assert(burial.state == 0 && burial.talk(burial_bits, BurialQuest::kKashya, 1).empty() && !burial.alert(burial_bits, BurialQuest::kKashya));
    assert(!burial.chain() && burial.state == 1 && burial.alert(burial_bits, BurialQuest::kKashya));
    assert(burial.talk(burial_bits, BurialQuest::kKashya, 1)[0].string == 81 && burial.talk(burial_bits, BurialQuest::kKashya, 1)[0].greet);
    assert(!burial.said(burial_bits, BurialQuest::kKashya, 81, 1) && burial.state == 2 && burial.log == 0 && quest::bit(burial_bits, 2, 2));
    burial.talk_closed(burial_bits, BurialQuest::kKashya);
    assert(burial.log == 1 && burial.talk(burial_bits, 155, 1)[0].string == 86 && !burial.alert(burial_bits, BurialQuest::kKashya));
    burial.enter(burial_bits, 1, 3, 1);                                                  // out of town: state 3, bit 3 (log 1)
    assert(burial.state == 3 && quest::bit(burial_bits, 2, 3) && burial.talk(burial_bits, BurialQuest::kKashya, 1)[0].string == 87);
    burial.enter(burial_bits, 3, BurialQuest::kBurial, 1);
    assert(burial.log == 2 && quest::bit(burial_bits, 2, 4));
    BurialQuest burial_again;
    burial_again.join(burial_bits);
    assert(burial_again.state == 3 && burial_again.log == 2);
    assert(burial.killed(burial_bits, true) && burial.state == 4 && quest::bit(burial_bits, 2, 13) && quest::bit(burial_bits, 2, 1) && !quest::bit(burial_bits, 2, 14));
    for (int i = 0; i < 15; ++i) burial.tick();                                        // 0xf ticks: the 16th step
    assert(burial.log == 2);
    burial.tick();
    assert(burial.log == 3 && burial.alert(burial_bits, BurialQuest::kKashya) && burial.talk(burial_bits, BurialQuest::kKashya, 1)[0].string == 92);
    assert(burial.talk(burial_bits, BurialQuest::kKashya, 1)[0].greet && burial.talk(burial_bits, 147, 1)[0].string == 95);
    assert(burial.said(burial_bits, BurialQuest::kKashya, 92, 1) && quest::bit(burial_bits, 2, 0) && !quest::bit(burial_bits, 2, 1) && burial.state == 5 && burial.log == 0xd);
    assert(!burial.said(burial_bits, BurialQuest::kKashya, 92, 1) && !burial.alert(burial_bits, BurialQuest::kKashya) && burial.chain());
    assert(burial.talk(burial_bits, 155, 1)[0].string == 96 && !burial.talk(burial_bits, BurialQuest::kKashya, 1)[0].greet);   // block 4 while in town
    auto partner_bits = burial_bits;                                                  // co-op: player 2, done too, not rewarded here
    assert(burial.talk(partner_bits, 155, 2).empty());
    burial.enter(burial_bits, 1, 2, 1);
    assert(burial.talk(burial_bits, 155, 1).empty());
    BurialQuest burial_done;                                                          // a later game: closed
    burial_done.join(burial_bits);
    assert(burial_done.chain() && burial_done.state == 0 && !burial_done.killed(burial_bits, true));
    // Killed far from the player: someone else's kill, no reward.
    QuestBits far_bits{};
    BurialQuest reach;
    assert(!reach.killed(far_bits, false) && quest::bit(far_bits, 2, 14) && !quest::bit(far_bits, 2, 1) && reach.talk(far_bits, BurialQuest::kKashya, 1).empty());
    assert(quest_name(183) == 3719 && quest_name(64) == 3714 && quest_name(185) == 0xe8c);
    assert(quest_name(164) == 3716 && quest_name(165) == 3716 && quest_name(305) == 923 && quest_name(20180) == 22641);   // row 100 (164) is found: 0x49f910 searches 100.. from it (bugs.md 46)

    // The Forgotten Tower: the tome read first (log 1); the Tower (log 4),
    // cellar 5 (log 2); the Countess's kill is the completion; the success
    // talk once, its replay until the player leaves town.
    QuestBits tower_bits{};
    TowerQuest tower;
    assert(tower.talk(tower_bits, 150, 1).empty() && !tower.alert(tower_bits, 150, 1));
    tower.read_tome(tower_bits, 1);
    assert(tower.state == 2 && tower.log == 1 && tower.tome_early && quest::bit(tower_bits, 5, 2));
    assert(tower.talk(tower_bits, 150, 1)[0].string == 133 && !tower.talk(tower_bits, 150, 1)[0].greet);
    assert(!tower.enter(tower_bits, 1, 3, 1));                                          // out of town: state 3, no mark
    assert(tower.state == 3 && !quest::bit(tower_bits, 5, 3) && tower.talk(tower_bits, 147, 1)[0].string == 139);
    assert(tower.enter(tower_bits, 6, TowerQuest::kTower, 1));                          // every player's to mark
    tower.mark(tower_bits);
    assert(tower.log == 4 && quest::bit(tower_bits, 5, 6));
    TowerQuest tower_again;
    tower_again.join(tower_bits);
    assert(tower_again.state == 3 && tower_again.log == 4);
    assert(tower.enter(tower_bits, 24, TowerQuest::kCellar, 1));
    tower.mark(tower_bits);
    assert(tower.state == 3 && tower.log == 2 && quest::bit(tower_bits, 5, 4));
    assert(tower.killed(tower_bits, true, 1) && quest::bit(tower_bits, 5, 0) && quest::bit(tower_bits, 5, 13) && tower.state == 5);
    assert(!tower.killed(tower_bits, true, 1));                                         // once
    {   // A game whose first join had it done (+9 clear): no kill for the record, so no treasure (0x59572a).
        TowerQuest done;
        done.join(tower_bits);
        const bool quest_kill = done.killed(tower_bits, true, 1);
        assert(!done.active && !quest_kill && !done.dead && done.state == 0 && done.log_in == 0);
    }
    for (int i = 0; i < 7; ++i) tower.tick();                                          // 7 ticks: the 8th step
    assert(tower.log == 2);
    tower.tick();
    assert(tower.log == 13);
    assert(tower.alert(tower_bits, 150, 1) && !tower.alert(tower_bits, 147, 1) && !tower.alert(tower_bits, 155, 1));
    assert(tower.talk(tower_bits, 155, 1)[0].string == 141 && tower.talk(tower_bits, 155, 1)[0].greet);
    assert(tower.said(tower_bits, 155, 141, 1) && !tower.due.has(1) && tower.told.has(1));
    assert(!tower.said(tower_bits, 150, 140, 1) && tower.talk(tower_bits, 150, 1)[0].string == 140 && !tower.talk(tower_bits, 150, 1)[0].greet);
    tower.enter(tower_bits, 1, 2, 1);
    assert(tower.talk(tower_bits, 150, 1).empty());
    // Not in cellar 5 at her death: bit 14, nothing to say.
    QuestBits away_bits{};
    TowerQuest away;
    assert(away.enter(away_bits, 6, TowerQuest::kTower, 1));
    away.mark(away_bits);
    assert(away.state == 2 && away.log == 3 && quest::bit(away_bits, 5, 2));
    assert(!away.killed(away_bits, false, 1) && quest::bit(away_bits, 5, 14) && !quest::bit(away_bits, 5, 0) && away.talk(away_bits, 150, 1).empty());
    // Tools of the Trade: the chain opens it; Charsi gives it; out of
    // town; the stand refuses below clvl 8, then drops the malus once;
    // Charsi takes it back; the imbue's used once.
    QuestBits tools_bits{};
    ToolsQuest tools;
    tools.join(tools_bits);
    assert(tools.state == 0 && tools.talk(tools_bits, ToolsQuest::kCharsi, false, 1).empty() && !tools.alert(tools_bits, ToolsQuest::kCharsi, false, 1));
    assert(!tools.open() && tools.state == 1 && tools.alert(tools_bits, ToolsQuest::kCharsi, false, 1));
    assert(tools.talk(tools_bits, ToolsQuest::kCharsi, false, 1)[0].string == 146 && tools.talk(tools_bits, ToolsQuest::kCharsi, false, 1)[0].greet);
    assert(!tools.said(tools_bits, ToolsQuest::kCharsi, 146, false) && tools.state == 2 && !quest::bit(tools_bits, 3, 2));
    tools.talk_closed(tools_bits, ToolsQuest::kCharsi);
    assert(quest::bit(tools_bits, 3, 2) && tools.log == 1 && tools.talk(tools_bits, 265, false, 1)[0].string == 147);
    tools.enter(tools_bits, 2);                                                      // not from town
    assert(tools.state == 2);
    tools.enter(tools_bits, 1);
    assert(tools.state == 3 && quest::bit(tools_bits, 3, 3) && tools.talk(tools_bits, ToolsQuest::kCharsi, false, 1)[0].string == 157);
    assert(tools.operate(tools_bits, 7) == ToolsQuest::Stand::refuse && tools.state == 3);
    assert(tools.operate(tools_bits, 8) == ToolsQuest::Stand::drop && tools.state == 4 && tools.log == 1);
    assert(tools.operate(tools_bits, 8) == ToolsQuest::Stand::none);
    assert(tools.talk(tools_bits, ToolsQuest::kCharsi, false, 8).empty());          // state 4: nothing till it's in hand
    assert(tools.picked_up(tools_bits) && quest::bit(tools_bits, 3, 6) && tools.log == 2 && !tools.picked_up(tools_bits));
    assert(tools.log_state(tools_bits, true, 8) == 2);
    assert(tools.talk(tools_bits, ToolsQuest::kCharsi, true, 7).empty() && !tools.alert(tools_bits, ToolsQuest::kCharsi, true, 7));
    assert(tools.alert(tools_bits, ToolsQuest::kCharsi, true, 8) && tools.talk(tools_bits, ToolsQuest::kCharsi, true, 8)[0].string == 163);
    assert(tools.talk(tools_bits, 150, true, 8)[0].string == 162);
    assert(!tools.said(tools_bits, ToolsQuest::kCharsi, 163, false));                 // not holding it
    assert(tools.said(tools_bits, ToolsQuest::kCharsi, 163, true) && tools.state == 5 && quest::bit(tools_bits, 3, 1) && quest::bit(tools_bits, 3, 13));
    tools.talk_closed(tools_bits, ToolsQuest::kCharsi);
    assert(tools.log == 0xd && tools.log_state(tools_bits, false, 8) == 10 && tools.open());   // passes the chain on
    tools.imbued(tools_bits);
    assert(quest::bit(tools_bits, 3, 0) && !quest::bit(tools_bits, 3, 1) && tools.log_state(tools_bits, false, 8) == 0xd);
    assert(!tools.alert(tools_bits, ToolsQuest::kCharsi, false, 8) && tools.talk(tools_bits, 150, false, 8).empty());
    // A later game: off; the stand says no.
    ToolsQuest later;
    later.join(tools_bits);
    assert(!later.active && later.open() && later.state == 0 && later.operate(tools_bits, 30) == ToolsQuest::Stand::refuse);
    assert(quest_name(163) == 3716);
    // The Search for Cain: Akara gives it; out of town; the tree's scroll;
    // Akara deciphers it; the stones in order (a wrong one ignored); the
    // Gibbet; camp Cain; Akara's ring, once.
    QuestBits cain_bits{};
    // The Cow Portal: Baal down (expansion) or Diablo (classic), the Cow King alive, the camp, once a game.
    assert(!CainQuest::cow_portal_opens(cain_bits, false, true, 1));
    quest::set(cain_bits, 0x28, 0);
    assert(CainQuest::cow_portal_opens(cain_bits, false, true, 1) && !CainQuest::cow_portal_opens(cain_bits, false, false, 1));
    assert(!CainQuest::cow_portal_opens(cain_bits, true, true, 1) && !CainQuest::cow_portal_opens(cain_bits, false, true, 40));
    quest::set(cain_bits, CainQuest::kQuest, 10);
    assert(!CainQuest::cow_portal_opens(cain_bits, false, true, 1));
    cain_bits = {};
    CainQuest cain;
    cain.join(cain_bits, false, false);
    cain.open();
    assert(cain.state == 1 && cain.alert(cain_bits, CainQuest::kAkara, false, 1) && cain.talk(cain_bits, CainQuest::kAkara, false, 1)[0].string == 97);
    assert(cain.talk(cain_bits, CainQuest::kAkara, false, 1)[0].greet && cain.talk(cain_bits, 150, false, 1).empty());
    cain.said(cain_bits, CainQuest::kAkara, 97, false, 1);
    cain.talk_closed(cain_bits, CainQuest::kAkara);
    assert(cain.state == 2 && cain.log == 1 && quest::bit(cain_bits, 4, 2) && cain.talk(cain_bits, 150, false, 1)[0].string == 98);
    cain.enter(cain_bits, 1, 2, 1);
    assert(cain.state == 3 && !quest::bit(cain_bits, 4, 3));                // out of camp: bit 3 waits for a Bark Scroll (FUN_00592e20)
    cain.item_event(cain_bits);
    assert(quest::bit(cain_bits, 4, 3) && cain.talk(cain_bits, CainQuest::kAkara, false, 1)[0].string == 104);
    assert(cain.tree(cain_bits, false) && cain.state == 4 && cain.log == 2 && !cain.tree(cain_bits, false));
    assert(cain.alert(cain_bits, CainQuest::kAkara, true, 1) && !cain.alert(cain_bits, CainQuest::kAkara, false, 1));
    assert(cain.talk(cain_bits, CainQuest::kAkara, true, 1)[0].string == 112 && cain.talk(cain_bits, 150, false, 1)[0].string == 105);
    assert(cain.said(cain_bits, CainQuest::kAkara, 112, false, 1) == CainQuest::Said::none);
    assert(cain.said(cain_bits, CainQuest::kAkara, 112, true, 1) == CainQuest::Said::decipher && cain.state == 5 && cain.deciphered);
    cain.talk_closed(cain_bits, CainQuest::kAkara);
    assert(cain.log == 3 && cain.talk(cain_bits, CainQuest::kAkara, false, 1)[0].string == 117);
    std::uint32_t seed_low = 1, seed_high = 666;
    cain.stone_order(seed_low, seed_high);
    auto order = cain.order;
    std::ranges::sort(order);
    assert(order == (std::array<int, 5>{ 17, 18, 19, 20, 21 }) && seed_low != 1);
    assert(cain.stone(cain_bits, cain.order[0], false, true) == CainQuest::Stone::none);            // no bkd
    assert(cain.stone(cain_bits, cain.order[1], true, true) == CainQuest::Stone::none);             // out of order
    for (int i = 0; i < 4; ++i) assert(cain.stone(cain_bits, cain.order[std::size_t(i)], true, true) == CainQuest::Stone::lit);
    assert(cain.stone(cain_bits, cain.order[4], true, true) == CainQuest::Stone::portal && cain.log == 4 && quest::bit(cain_bits, 4, 4));
    assert(cain.stone(cain_bits, cain.order[4], true, true) == CainQuest::Stone::none);
    assert(cain.gibbet(cain_bits, true) && quest::bit(cain_bits, 4, 1) && quest::bit(cain_bits, 4, 13) && !cain.gibbet(cain_bits, true));
    cain.rescued(true);                                      // Tristram Cain walks to his portal: not due yet
    assert(cain.log == 6 && !cain.camp_due && !cain.enter(cain_bits, CainQuest::kTristram, 1, 1));
    CainQuest no_room;                                       // his spawn failed: straight to the camp
    no_room.rescued(false);
    assert(no_room.camp_due && no_room.log == 6);
    cain.portal_entered();
    // His portal (FUN_005942c0, 25 frames an event): mode 3 at the first event after he's in (not before 50), mode 4 the next.
    assert(CainQuest::portal_closed_frame(10) == 75 && CainQuest::portal_closed_frame(60) == 100 && CainQuest::portal_closed_frame(75) == 125);
    // Its look by mode (FUN_005942c0's events 25 frames apart): OP, ON, S1 the
    // 25 before mode 4, then S2 for good; not closing, ON on and on.
    assert(CainQuest::portal_mode(0, 75) == 1 && CainQuest::portal_mode(24, 75) == 1 && CainQuest::portal_mode(25, 75) == 2);
    assert(CainQuest::portal_mode(49, 75) == 2 && CainQuest::portal_mode(50, 75) == 3 && CainQuest::portal_mode(74, 75) == 3);
    assert(CainQuest::portal_mode(75, 75) == 4 && CainQuest::portal_mode(100000, 75) == 4 && CainQuest::portal_mode(100000, 0) == 2);
    assert(!cain.camp_cain && cain.enter(cain_bits, CainQuest::kTristram, 1, 1) && !cain.camp_cain);   // due: FUN_00592960 tries
    cain.camp_made();                                                // it found him a spot (World::place_camp_cain)
    assert(cain.camp_cain && !cain.camp_spawn());
    assert(cain.alert(cain_bits, CainQuest::kCampCain, false, 1) && cain.talk(cain_bits, CainQuest::kCampCain, false, 1)[0].string == 123);
    cain.said(cain_bits, CainQuest::kCampCain, 123, false, 1);
    assert(!cain.alert(cain_bits, CainQuest::kCampCain, false, 1) && !cain.talk(cain_bits, CainQuest::kCampCain, false, 1)[0].greet);
    assert(cain.alert(cain_bits, CainQuest::kAkara, false, 1) && cain.talk(cain_bits, CainQuest::kAkara, false, 1)[0].string == 118);
    assert(cain.said(cain_bits, CainQuest::kAkara, 118, false, 1) == CainQuest::Said::ring && quest::bit(cain_bits, 4, 0) && !quest::bit(cain_bits, 4, 1));
    assert(cain.state == 6 && cain.log == 0xd && cain.rescued_flag);
    assert(cain.said(cain_bits, CainQuest::kAkara, 118, false, 1) == CainQuest::Said::none);

    // Not rescued before Act 2: the Rogues get him (bit 14, camp Cain's
    // other line); a later game with it done has camp Cain from the start.
    QuestBits late_bits{};
    CainQuest late;
    late.join(late_bits, false, false);
    late.open();
    late.enter(late_bits, 1, d2d::rules::level_ids::kLutGholein, 1);
    assert(late.state == 7 && late.log == 5 && quest::bit(late_bits, 4, 14) && late.missed.has(1) && late.camp_due);
    assert(late.enter(late_bits, d2d::rules::level_ids::kLutGholein, 1, 1) && late.talk(late_bits, CainQuest::kCampCain, false, 1)[0].string == 125);
    late.said(late_bits, CainQuest::kCampCain, 125, false, 1);
    assert(late.talk(late_bits, CainQuest::kCampCain, false, 1)[0].string == 123);    // game.exe's: rec+0x1c, not list B yet
    late.said(late_bits, CainQuest::kCampCain, 123, false, 1);
    assert(late.talk(late_bits, CainQuest::kCampCain, false, 1)[0].string == 125 && !late.talk(late_bits, CainQuest::kCampCain, false, 1)[0].greet);
    CainQuest next_game;
    next_game.join(cain_bits, false, false);
    assert(!next_game.active && next_game.camp_spawn() && next_game.stones_init() && !next_game.stones_init());
    assert(next_game.camp_spawn() && !next_game.camp_cain);          // due till FUN_00592960 finds him a spot
    next_game.camp_made();
    assert(!next_game.camp_spawn() && next_game.camp_cain && !next_game.camp_due);

    // The log state sent for a record without its own (FUN_00543f90).
    QuestBits log_bits{};
    assert(quest_log(log_bits, 1, 3, 2, 4) == 2 && quest_log(log_bits, 1, 5, 13, 4) == 12);
    quest::set(log_bits, 1, 13);
    assert(quest_log(log_bits, 1, 5, 13, 4) == 13);
    quest::set(log_bits, 1, 14);
    assert(quest_log(log_bits, 1, 3, 2, 4) == 12);
    assert(quest_log(log_bits, 4, 5, 6, 6) == 12 && quest_log(log_bits, 4, 6, 13, 6) == 12);   // Cain: missed the rescue
    quest::set(log_bits, 4, 13);
    assert(quest_log(log_bits, 4, 5, 6, 6) == 6);
    // a2q3 (record 10, quest 11: 0x544012) keeps its log 4 when it's over; a2q2 (quest 10) doesn't.
    assert(quest_log(log_bits, 11, 4, 4, 4) == 4 && quest_log(log_bits, 11, 4, 3, 4) == 12 && quest_log(log_bits, 10, 4, 4, 4) == 12);
    // a4q1 and a4q3 are over from state 4 (+0xd: 0x5b42b0, 0x5b6610).
    assert((IzualQuest{ .state = 4, .log = 4 }.log_state(log_bits)) == 12 && (HellforgeQuest{ .state = 4, .log = 1 }.log_state(log_bits)) == 12);

    // The log (FUN_004a1950): hidden till there's something to say.
    QuestBits text_bits{};
    QuestState log_state{};
    for (int quest = 1; quest <= 6; ++quest) assert(quest_text(text_bits, quest, log_state).shown == 2);
    log_state.log[1] = 1;
    auto text = quest_text(text_bits, 1, log_state);
    assert(text.string == 3735 && text.speech == 64 && text.shown == 3 && text.count == -1);
    log_state.log[1] = 4; log_state.den_left = 5;
    text = quest_text(text_bits, 1, log_state);
    assert(text.string == 3738 && text.count == 5);
    log_state.den_left = 1;
    assert(quest_text(text_bits, 1, log_state).string == 3739);
    quest::set(text_bits, 1, 13); quest::set(text_bits, 1, 1);                                     // the reward's due: state 4 + 1
    text = quest_text(text_bits, 1, log_state);
    assert(text.string == 3740 && text.speech == 64 && text.count == -1);
    quest::set(text_bits, 1, 1, false); quest::set(text_bits, 1, 0);                              // done in this game: the animation
    text = quest_text(text_bits, 1, log_state);
    assert(text.string == 3726 && text.speech == 76 && text.shown == 0);
    quest::set(text_bits, 1, 12);
    assert(quest_text(text_bits, 1, log_state).shown == 1);
    quest::set(text_bits, 1, 13, false);                                                    // done in a game before
    text = quest_text(text_bits, 1, log_state);
    assert(text.string == 3728 && text.speech == 76);
    log_state.log[2] = 2;
    assert(quest_text(text_bits, 2, log_state).string == 3742 && quest_text(text_bits, 2, log_state).speech == 81);
    quest::set(text_bits, 6, 13); quest::set(text_bits, 6, 1);                                     // Andariel's reward due: state 10
    assert(quest_text(text_bits, 6, log_state).string == 3760 && quest_text(text_bits, 6, log_state).speech == 166);
    log_state.log[3] = 0xd; quest::set(text_bits, 3, 13);                                    // Tools: no reward state, the server's 13
    text = quest_text(text_bits, 3, log_state);
    assert(text.string == 3726 && text.speech == 146 && text.shown == 0);
    log_state.log[4] = 12;                                                             // another player's: 3727 reads 3729
    assert(quest_text(text_bits, 4, log_state).string == 3729);
    log_state.game[5] = 1 << 13;                                                       // the Countess dead in this game, not by us
    text = quest_text(text_bits, 5, log_state);
    assert(text.string == 3729 && text.speech == 0 && text.shown == 3);
    log_state.multiplayer = true;                                                      // a joined game (DAT_007a0610 9): ...Multi, 3727 kept
    assert(quest_text(text_bits, 5, log_state).string == 3730 && quest_text(text_bits, 4, log_state).string == 3727);
    log_state.multiplayer = false;
    {   // The Seven Tombs' own case (record 0x723a64): quest 14's bit 3 / 4, the Summoner's done at log state 1.
        QuestBits tomb_bits{};
        QuestState tomb_state{};
        quest::set(tomb_bits, 14, 3);
        text = quest_text(tomb_bits, 14, tomb_state);
        assert(text.string == 965 && text.speech == 302 && text.shown == 3 && text.state == 5 && !text.marks);
        quest::set(tomb_bits, 14, 3, false); quest::set(tomb_bits, 14, 4);
        assert(quest_text(tomb_bits, 14, tomb_state).string == 966 && quest_text(tomb_bits, 14, tomb_state).state == 6);
        tomb_state.log[14] = 1; quest::set(tomb_bits, 12, 0);
        assert(quest_text(tomb_bits, 14, tomb_state).string == 961 && quest_text(tomb_bits, 14, tomb_state).speech == 396);
        quest::set(tomb_bits, 14, 13);                                                       // in this game: the general path
        assert(quest_text(tomb_bits, 14, tomb_state).state != 7);
    }
    {   // Acts 4 and 5 (records 19..27, 0x723c64 on; #685), and their own cases.
        QuestBits act45_bits{};
        QuestState act45_state{};
        assert(quest_text(act45_bits, 28, act45_state).shown == 2 && quest_text(act45_bits, 41, act45_state).shown == 2);   // no record
        quest::set(act45_bits, 25, 0);                                                        // Izual done in a game before: state 11
        assert(quest_text(act45_bits, 25, act45_state).string == 3728 && quest_text(act45_bits, 25, act45_state).speech == 675);
        quest::set(act45_bits, 27, 1); quest::set(act45_bits, 27, 15);                          // the Hellforge closed: state 10, shown done
        assert(quest_text(act45_bits, 27, act45_state).string == 3728 && quest_text(act45_bits, 27, act45_state).shown == 1);
        quest::set(act45_bits, 35, 1); quest::set(act45_bits, 35, 0);                           // the Siege with bit 1: state 4, done or not
        text = quest_text(act45_bits, 35, act45_state);
        assert(text.string == 21786 && text.speech == 20090 && text.state == 4);
        quest::set(act45_bits, 37, 1); quest::set(act45_bits, 37, 15);                          // Prison of Ice: 5, 6 with bit 8, 10 with 8 and 9
        assert(quest_text(act45_bits, 37, act45_state).state == 5 && quest_text(act45_bits, 37, act45_state).string == 22631);
        quest::set(act45_bits, 37, 8);
        assert(quest_text(act45_bits, 37, act45_state).state == 6 && quest_text(act45_bits, 37, act45_state).string == 22632);
        quest::set(act45_bits, 37, 9);
        assert(quest_text(act45_bits, 37, act45_state).state == 10 && quest_text(act45_bits, 37, act45_state).string == 22631);
        quest::set(act45_bits, 38, 1); quest::set(act45_bits, 38, 15);                          // Betrayal: 4, 5 with bit 4
        assert(quest_text(act45_bits, 38, act45_state).state == 4 && quest_text(act45_bits, 38, act45_state).string == 22636);
        quest::set(act45_bits, 38, 4);
        assert(quest_text(act45_bits, 38, act45_state).string == 21790 && quest_text(act45_bits, 38, act45_state).speech == 20148);
        quest::set(act45_bits, 39, 13); quest::set(act45_bits, 39, 1);                          // Rite of Passage's reward due: state 3 + 1
        assert(quest_text(act45_bits, 39, act45_state).string == 22639 && quest_text(act45_bits, 39, act45_state).state == 4);
        act45_state.log[40] = 2;
        assert(quest_text(act45_bits, 40, act45_state).string == 21881 && quest_text(act45_bits, 40, act45_state).speech == 20169);
    }
    quest::set(text_bits, 5, 1); quest::set(text_bits, 5, 15);                                     // closed with the reward due: state 10, none
    assert(quest_text(text_bits, 5, log_state).shown == 2);
    quest::set(text_bits, 2, 1); quest::set(text_bits, 2, 15);
    assert(quest_text(text_bits, 2, log_state).string == 3743);
    // The state the picker keeps (0x7bf380) and whether its change is news.
    text = quest_text(text_bits, 2, log_state);
    assert(text.state == 10 && !text.marks);                                           // closed, reward due
    assert(quest_text(text_bits, 4, log_state).state == 12 && quest_text(text_bits, 4, log_state).marks);
    assert(quest_text(text_bits, 1, log_state).state == 11 && !quest_text(text_bits, 1, log_state).marks);
    assert(quest_text(QuestBits{}, 1, QuestState{}).state == -1);                      // hidden: kept as it was

    // The log's tabs (FUN_004a2220) and the quest it opens on (FUN_004a3220).
    QuestBits act_bits{};
    assert(quest_act_open(act_bits, 0, false) && !quest_act_open(act_bits, 1, true) && quest_log_act(act_bits, 3) == 0);
    quest::set(act_bits, 7, 0); quest::set(act_bits, 15, 0);
    assert(quest_log_act(act_bits, 3) == 2 && quest_act_open(act_bits, 2, false));
    quest::set(act_bits, 23, 0); quest::set(act_bits, 26, 0);
    assert(quest_act_open(act_bits, 4, true) && !quest_act_open(act_bits, 4, false) && quest_log_act(act_bits, 4) == 4);
    const std::vector<QuestLogPick> tab = { { 0, 1, false }, { 1, 3, false }, { 4, 3, true }, { 2, 0, false } };
    assert(quest_log_pick(tab, -1, -1) == 4);                                          // news first, in the table's order
    assert(quest_log_pick(tab, 5, -1) == 5);                                           // the Quest Log button's quest
    assert(quest_log_pick({ { 0, 1, false }, { 2, 0, false } }, -1, 3) == 2);           // a done animation to play
    assert(quest_log_pick({ { 0, 1, false }, { 1, 3, false }, { 4, 3, false } }, -1, -1) == 1);   // the first under way
    assert(quest_log_pick({ { 0, 1, false }, { 1, 3, false } }, -1, 0) == 0);           // else the one last clicked
    assert(quest_log_pick({}, -1, 2) == -1);

    // The chain (+0xf0 / +0x10: 1 → 2 → 4 → 3 → 6, 5 → 3), from quest 1 at
    // the first join (FUN_00546270).
    struct Game {
        DenQuest den; BurialQuest burial; CainQuest cain; TowerQuest tower; ToolsQuest tools; AndyQuest andy;
        explicit Game(const QuestBits& bits) {
            den.join(bits); burial.join(bits); cain.join(bits, false, false); tower.join(bits); tools.join(bits); andy.join(bits);
            run(1);
        }
        void run(int quest) { chain(quest, den, burial, cain, tower, tools, andy); }
    };
    QuestBits chain_bits{};
    Game fresh(chain_bits);
    assert(fresh.burial.state == 0 && fresh.cain.state == 0 && fresh.tools.state == 0 && fresh.andy.start_in == 0);
    fresh.den.state = 5;                                                               // Akara's reward (FUN_0058fdd0)
    fresh.run(1);
    assert(fresh.burial.state == 1 && fresh.cain.state == 0);
    fresh.tower.state = 5;                                                             // the Countess's success talk (FUN_00594960)
    fresh.run(5);
    assert(fresh.tools.state == 1 && fresh.andy.start_in == 0);
    fresh.cain.state = 6;                                                             // Akara's ring (FUN_00592250)
    fresh.run(4);
    assert(fresh.tools.state == 1);                                                    // Tools holds it
    fresh.tools.state = 5;                                                             // the malus back (FUN_00591490)
    fresh.run(3);
    assert(fresh.andy.start_in == 21);
    quest::set(chain_bits, 1, 0);
    assert(Game(chain_bits).burial.state == 1 && Game(chain_bits).cain.state == 0);
    quest::set(chain_bits, 2, 15);
    assert(Game(chain_bits).cain.state == 1 && Game(chain_bits).tools.state == 0);
    quest::set(chain_bits, 4, 0);
    assert(Game(chain_bits).tools.state == 1 && Game(chain_bits).andy.start_in == 0);
    quest::set(chain_bits, 3, 0);
    Game late_game(chain_bits);
    assert(late_game.andy.start_in == 21);
    for (int i = 0; i < 21; ++i) late_game.andy.tick();
    assert(late_game.andy.state == 1);

    // Lut Gholein's palace (a2q4.cpp): a fresh act 2 has Jerhyn outside and
    // the guard at the gate; the Arcane Sanctuary done here moves him in
    // (west of the gate while the Seven Tombs wait), the Seven Tombs given
    // moves him east, and act 3 open sends the guard away.
    // The game's flags and the Seven Tombs record (open, state) only.
    QuestBits game{};
    auto spots = palace_spots(game, true, 1);
    assert(spots.outside && spots.guard && !spots.palace);
    quest::set(game, 12, 13);
    quest::set(game, 9, 13);
    spots = palace_spots(game, true, 1);
    assert(!spots.outside && spots.palace && spots.palace_west);
    spots = palace_spots(game, true, 2);
    assert(!spots.outside && spots.palace && !spots.palace_west);
    quest::set(game, 14, 13);
    assert(!palace_spots(game, false, 5).guard);

    // Act 2's opening: Jerhyn greets with his "!" until heard, which is
    // the player's bit 0 and the game's bit 13 (him into the palace).
    QuestBits opening{}, opening_game{};
    ActTwoOpening act_two;
    quest::Players cain_missed;
    assert(ActTwoOpening::alert(opening, ActTwoOpening::kJerhyn) && act_two.talk(opening, ActTwoOpening::kJerhyn, 1, cain_missed).size() == 1);
    act_two.said(opening, opening_game, ActTwoOpening::kJerhyn, ActTwoOpening::kGreeting, 1);
    assert(quest::bit(opening, 8, 0) && quest::bit(opening_game, 8, 13) && !ActTwoOpening::alert(opening, ActTwoOpening::kJerhyn));
    // Cain's 125 for a player who missed his rescue, once (FUN_005986b0 / LAB_00598640).
    assert(act_two.talk(opening, ActTwoOpening::kCain, 1, cain_missed).empty());
    quest::set(opening, 4, 14);
    cain_missed.add(1);
    const auto rescued = act_two.talk(opening, ActTwoOpening::kCain, 1, cain_missed);
    assert(rescued.size() == 1 && rescued[0].string == 125 && rescued[0].greet && !cain_missed.has(1));
    act_two.said(opening, opening_game, ActTwoOpening::kCain, 125, 1);
    assert(act_two.talk(opening, ActTwoOpening::kCain, 1, cain_missed).empty());
    assert(palace_spots(opening_game, true, 1).palace);

    // Radament's Lair: Atma's "!" from the start; her 304 heard (talk shut)
    // logs it; out of town is under way; the kill marks 13 / 1 / 5 and drops
    // the book; her thanks is done; reading the book is the skill point.
    QuestBits lair{}, lair_game{};
    RadamentQuest radament;
    radament.join(lair, lair_game, false);
    assert(radament.alert(lair, RadamentQuest::kAtma) && radament.talk(lair, RadamentQuest::kAtma, 1)[0].string == 304);
    radament.said(lair, lair_game, RadamentQuest::kAtma, RadamentQuest::kInit, 1);
    radament.talk_closed(lair, RadamentQuest::kAtma);
    assert(radament.state == 2 && radament.log == 1 && quest::bit(lair, 9, 2));
    radament.enter(lair, level_ids::kLutGholein, 1);
    assert(radament.state == 3 && quest::bit(lair, 9, 3));
    const auto kill = radament.killed(lair, lair_game, true, false);
    assert(kill.books == 1 && kill.took_part && quest::bit(lair, 9, 13) && quest::bit(lair, 9, 1) && quest::bit(lair, 9, 5) && quest::bit(lair_game, 9, 13));
    for (int i = 0; i < 12; ++i) radament.tick();
    assert(radament.log != 3);                                                         // 0xc ticks: the 13th step
    radament.tick();
    assert(radament.log == 3 && radament.alert(lair, RadamentQuest::kAtma) && radament.talk(lair, RadamentQuest::kAtma, 1)[0].string == 334);
    radament.said(lair, lair_game, RadamentQuest::kAtma, RadamentQuest::kSuccess, 1);
    assert(radament.state == 5 && radament.log == 0xd && quest::bit(lair, 9, 0) && !quest::bit(lair, 9, 1));
    assert(RadamentQuest::read_book(lair) && !quest::bit(lair, 9, 5) && !RadamentQuest::read_book(lair));
    QuestBits lost = lair;                    // done, the book unread and gone: done again later
    quest::set(lost, 9, 5);
    RadamentQuest relost;
    relost.join(lost, lair_game, false);
    assert(!relost.open && !quest::bit(lost, 9, 0) && !quest::bit(lost, 9, 5));

    // The Tainted Sun: the Lost City starts the timer; dark, Drognan tells
    // it, out of town, the temple, the altar (credit, an amulet), the log's
    // timer, any thanks with the reward due is done. Having it with the
    // amulet: refused.
    QuestBits sun{}, sun_game{};
    TaintedSunQuest tainted;
    tainted.join(sun, sun_game);
    assert(!tainted.enter(level_ids::kLutGholein, level_ids::kRockyWaste, 1) && tainted.enter(43, TaintedSunQuest::kLostCity, 1));
    tainted.dark_in = 3;
    for (int i = 0; i < 4; ++i) tainted.tick(sun);
    assert(tainted.dark && tainted.state == 1 && tainted.log == 1 && quest::bit(sun, 11, 2));
    assert(tainted.alert(sun, TaintedSunQuest::kDrognan) && tainted.talk(sun, TaintedSunQuest::kDrognan, 1)[0].string == 348);
    tainted.said(sun, sun_game, TaintedSunQuest::kDrognan, TaintedSunQuest::kTold, 1);
    assert(tainted.state == 2 && tainted.log == 2 && quest::bit(sun, 11, 3));
    tainted.enter(level_ids::kLutGholein, level_ids::kRockyWaste, 1);
    assert(tainted.state == 3);
    tainted.altar_seen();
    const auto altar = tainted.use_altar(sun, sun_game, false, false);
    assert(altar.used && altar.amulets == 1 && altar.took_part && !tainted.dark && tainted.state == 4 && quest::bit(sun, 11, 1) && quest::bit(sun_game, 11, 13));
    assert(!tainted.use_altar(sun, sun_game, false, false).used && tainted.use_altar(sun, sun_game, true, false).refused);
    for (int i = 0; i < 10; ++i) tainted.tick(sun);
    assert(tainted.log != 3);                                                          // 10 ticks: the 11th step
    tainted.tick(sun);
    assert(tainted.log == 3 && tainted.talk(sun, 176, 1)[0].string == 368);
    tainted.said(sun, sun_game, 176, 368, 1);
    assert(tainted.state == 5 && tainted.log == 0xd && quest::bit(sun, 11, 0) && !quest::bit(sun, 11, 1));

    // The Horadric Staff: Cain greets with the first part not shown (the
    // Cube, then the scroll, the amulet, the shaft); the scroll read goes;
    // the log follows what's carried; the chests give each part once.
    QuestBits horadric{};
    quest::set(horadric, 7, 0);                     // Act 1 over: the log shows it
    HoradricStaffQuest staff;
    HoradricStaffQuest::Items carried{ .scroll = true };
    assert(staff.log_state(horadric, carried, false) == 1 && HoradricStaffQuest::alert(horadric, HoradricStaffQuest::kCain, carried));
    assert(staff.talk(horadric, HoradricStaffQuest::kCain, carried, 1)[0].string == 335 && staff.talk(horadric, HoradricStaffQuest::kCain, carried, 1)[0].greet);
    assert(staff.said(horadric, HoradricStaffQuest::kCain, 335, 1) && quest::bit(horadric, 10, 3));
    carried = { .shaft = true, .cube = true };
    assert(staff.talk(horadric, HoradricStaffQuest::kCain, carried, 1)[0].string == 338);
    assert(!staff.said(horadric, HoradricStaffQuest::kCain, 338, 1) && staff.talk(horadric, HoradricStaffQuest::kCain, carried, 1)[0].string == 337);
    staff.said(horadric, HoradricStaffQuest::kCain, 337, 1);
    assert(!HoradricStaffQuest::alert(horadric, HoradricStaffQuest::kCain, carried) && !staff.talk(horadric, HoradricStaffQuest::kCain, carried, 1)[0].greet);
    carried.amulet = true;
    assert(staff.log_state(horadric, carried, true) == 3);
    assert(staff.chest(HoradricStaffQuest::kCubeChest, horadric, {}) == "box" && staff.chest(HoradricStaffQuest::kCubeChest, horadric, carried).empty());
    assert(staff.log_state(horadric, {}, false) == 2);
    staff.join(horadric, { .cube = true }, false);
    assert(!quest::bit(horadric, 10, 5) && quest::bit(horadric, 10, 6));   // the shaft's gone: not shown any more

    // The Arcane Sanctuary: the staff made opens it; Drognan, Jerhyn, the
    // Sanctuary, the journal (done for a player there), its 396 in the
    // journal's room opens the way to the Canyon once.
    QuestBits sanctuary{}, sanctuary_game{};
    {   // The guard's "Halt" on his "!" (FUN_004b3380): no talk, bits 8 and 1 clear, the harem shut.
        QuestBits guard_bits{};
        assert(ArcaneQuest::guard_halts(false, guard_bits, false));
        assert(!ArcaneQuest::guard_halts(true, guard_bits, false) && !ArcaneQuest::guard_halts(false, guard_bits, true));
        quest::set(guard_bits, ArcaneQuest::kQuest, 8);
        assert(!ArcaneQuest::guard_halts(false, guard_bits, false));
        guard_bits = {};
        quest::set(guard_bits, ArcaneQuest::kQuest, 1);
        assert(!ArcaneQuest::guard_halts(false, guard_bits, false));
        guard_bits = {};
        quest::set(guard_bits, ArcaneQuest::kQuest, 7);   // the first line heard: still halts
        assert(ArcaneQuest::guard_halts(false, guard_bits, false));
    }
    ArcaneQuest arcane;
    arcane.staff_made(sanctuary);
    assert(arcane.state == 1 && arcane.log == 1 && arcane.alert(sanctuary, ArcaneQuest::kDrognan));
    auto roll = [] { return 1u; };
    assert(arcane.talk(sanctuary, ArcaneQuest::kGuard, roll, 1)[0].string == 186 && arcane.alert(sanctuary, ArcaneQuest::kGuard));
    arcane.said(sanctuary, sanctuary_game, ArcaneQuest::kDrognan, ArcaneQuest::kToJerhyn, 0, 1);
    arcane.talk_closed(sanctuary, ArcaneQuest::kDrognan);
    assert(arcane.state == 2 && arcane.log == 2 && arcane.guard_in && quest::bit(sanctuary, 12, 2) && arcane.talk(sanctuary, ArcaneQuest::kGuard, roll, 1)[0].string == 188);
    arcane.said(sanctuary, sanctuary_game, ArcaneQuest::kJerhyn, ArcaneQuest::kToPalace, 0, 1);
    assert(arcane.state == 3 && arcane.log == 3 && quest::bit(sanctuary, 12, 3));
    arcane.enter(sanctuary, 54, ArcaneQuest::kSanctuary, 1);
    assert(arcane.state == 4 && arcane.log == 4 && quest::bit(sanctuary, 12, 5));
    if (arcane.journal(7)) ArcaneQuest::journal_credit(sanctuary, true);
    assert(arcane.state == 5 && quest::bit(sanctuary, 12, 0) && quest::bit(sanctuary, 12, 1) && quest::bit(sanctuary, 12, 13) && !quest::bit(sanctuary, 12, 5));
    assert(!arcane.said(sanctuary, sanctuary_game, -1, ArcaneQuest::kJournal, 3, 1) && arcane.log == 5);
    assert(arcane.said(sanctuary, sanctuary_game, -1, ArcaneQuest::kJournal, 7, 1) && quest::bit(sanctuary_game, 12, 13));
    assert(!arcane.said(sanctuary, sanctuary_game, -1, ArcaneQuest::kJournal, 7, 1));
    arcane.said(sanctuary, sanctuary_game, 176, 406, 0, 1);
    assert(!quest::bit(sanctuary, 12, 1) && arcane.rewarded.has(1));

    // The Summoner: going for the player opens it; his death credits a
    // player by him; three ticks on (the 4th quest step) the voice, three more (the 8th) log 4
    // (LAB_0059bfd0 runs twice); the town's thanks are done.
    QuestBits summoning{}, summoning_game{};
    SummonerQuest summoner;
    summoner.engaged(summoning);
    assert(summoner.state == 1 && summoner.log == 2 && quest::bit(summoning, 13, 2) && summoner.talk(summoning, 176, 1)[0].string == 414);
    assert(summoner.killed(summoning, true) && quest::bit(summoning, 13, 13) && quest::bit(summoning, 13, 1) && summoner.state == 2);
    assert(!summoner.tick() && !summoner.tick() && !summoner.tick() && summoner.tick() && summoner.log != 4);
    assert(!summoner.tick() && !summoner.tick() && !summoner.tick() && !summoner.tick() && summoner.log == 4 && summoner.log_in == 0);
    assert(SummonerQuest::alert(summoning, 176) && summoner.talk(summoning, 176, 1)[0].string == 427 && summoner.talk(summoning, 176, 1)[0].greet);
    summoner.said(summoning, summoning_game, 427, 1);
    assert(summoner.state == 3 && summoner.log == 0xd && quest::bit(summoning, 13, 0) && !quest::bit(summoning, 13, 1));

    // The Seven Tombs: the staff in the orifice (FUN_0059dd80) sets the way
    // down's timer to (Range - 75) / 20 ticks of horadricstaff (440: 18); it
    // opens on the 19th quest step (FUN_0059d870).
    static_assert(SevenTombsQuest::staff_ticks(440) == 18);
    QuestBits staff_bits{};
    SevenTombsQuest orifice;
    orifice.staff_in(staff_bits, SevenTombsQuest::staff_ticks(440));
    assert(quest::bit(staff_bits, 10, 0) && quest::bit(staff_bits, 10, 13));
    for (int step = 0; step < 18; ++step) assert(!orifice.tick());
    assert(orifice.tick() && orifice.lair_open);
    {   // The Rite of Passage and the Summit's town portals (FUN_0058cf00 / FUN_0058cf50, data +0xc).
        RiteQuest rite;
        rite.heard = rite.awake = true; rite.made = rite.alive = 3;
        assert(rite.portal_opened() && rite.portals == 1 && !rite.awake && rite.alive == 0);   // opened there: reset
        rite.heard = rite.awake = true; rite.alive = 3;
        assert(!rite.ancient_fell(0) && !rite.ancient_died() && rite.alive == 3);              // none counts with it open
        rite.portal_closed();
        assert(rite.portals == 0 && rite.awake && !rite.ancient_died() && rite.alive == 2);                 // counted, not the last
        assert(!rite.died(true) && rite.alive == 2 && rite.died(false) && !rite.awake);        // a death resets with no one else there
        rite.done = true;
        assert(!rite.portal_opened() && rite.portals == 0);
    }
    // A cage's portal (FUN_005888d0): the dead door's subtile + 2 on x, never a free-spot search.
    assert(RescueQuest::portal_spot(100, 40) == std::pair(102.5f / 5, 40.5f / 5));
    // Rescue on Mount Arreat's count (FUN_00588c50): five a cage not up, and the made neither freed nor dead.
    RescueQuest soldiers;
    assert(soldiers.left() == 15);
    soldiers.cages[0].raised = true;
    for (int which = 0; which < RescueQuest::kPerCage; ++which) soldiers.prisoner_made(0, which, 100 + which);
    soldiers.freed = 2; soldiers.dead = 1;
    assert(soldiers.left() == 10 + 2);
    // Qual-Kehk paid (FUN_00587b00): the player on record +0x1c, his talk block 4 (FUN_00587d30) till they
    // leave Harrogath (FUN_00588200) or the game; then nothing, the quest done.
    {
        RescueQuest paid_out;
        paid_out.state = 4;
        QuestBits rescue_bits{};
        quest::set(rescue_bits, RescueQuest::kQuest, 1);
        constexpr int kPlayer = 7, kOther = 8;
        const auto heard = paid_out.said(rescue_bits, RescueQuest::kQualKehk, RescueQuest::kReward, kPlayer);
        assert(heard.runes == 3 && quest::bit(rescue_bits, RescueQuest::kQuest, 0) && !quest::bit(rescue_bits, RescueQuest::kQuest, 1));
        const auto thanks = paid_out.talk(rescue_bits, RescueQuest::kQualKehk, kPlayer);
        assert(thanks.size() == 1 && thanks[0].string == 20110 && !thanks[0].greet);    // block 4's, no "!"
        assert(paid_out.talk(rescue_bits, RescueQuest::kQualKehk, kOther).empty());
        paid_out.enter(rescue_bits, act5_detail::kHarrogath, act5_detail::kFrigidHighlands, kPlayer);   // a waypoint up: kept
        assert(!paid_out.talk(rescue_bits, RescueQuest::kQualKehk, kPlayer).empty());
        paid_out.enter(rescue_bits, act5_detail::kHarrogath, act5_detail::kBloodyFoothills, kPlayer);
        assert(paid_out.talk(rescue_bits, RescueQuest::kQualKehk, kPlayer).empty());
    }
    // Its log line 22624 ("Rescue %d more Soldiers...") prints it (0x4a2016); at 0, 3729 in its place.
    QuestState arreat_state{};
    arreat_state.log[36] = 2;
    arreat_state.arreat_left = 12;
    const auto arreat_text = quest_text(QuestBits{}, 36, arreat_state);
    std::printf("Mount Arreat's state 2: string %d, count %d\n", arreat_text.string, arreat_text.count);
    assert(arreat_text.string == 22624 && arreat_text.count == 12);
    arreat_state.arreat_left = 0;
    assert(quest_text(QuestBits{}, 36, arreat_state).string == 3729);
    std::puts("ok");
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quests: %s\n", error.what());
    return 1;
}
