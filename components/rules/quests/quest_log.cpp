// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of quest_log.hpp's functions; their notes are in the header.
#include "quest_log.hpp"

#include <act1/tower.hpp>
#include <act2/tainted_sun.hpp>
#include <quest.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <vector>

namespace d2d::rules {

QuestText quest_text(const d2d::rules::QuestBits& quest_bits, int quest, const QuestState& quest_state) {
    // The entries at 0x723f30: quests 1..6, 9..14, 17..22, 25..27 and 35..40 have a record.
    const bool act4 = quest >= 25 && quest <= 27, act5 = quest >= 35 && quest <= 40;
    if (!act4 && !act5 && (quest < 1 || quest > 22 || quest == 7 || quest == 8 || quest == 15 || quest == 16)) return {};
    const auto& rec = kQuestLogRecords[std::size_t(quest - (quest < 7 ? 1 : quest < 15 ? 3 : quest < 23 ? 5 : act4 ? 7 : 14))];
    auto flag = [&](int bit) { return d2d::rules::quest::bit(quest_bits, quest, bit); };
    auto game = [&](int bit) { return (quest_state.game[std::size_t(quest)] >> bit & 1) != 0; };
    auto entry = [&](int string, int speech, int shown, int state, bool marks) {
        return QuestText{ string == 3725 ? 0 : string, -1, speech == 3725 ? 0 : speech, shown, state, marks };
    };
    const bool bit0 = flag(0), bit1 = flag(1), b13 = flag(13);
    int log_state = quest_state.log[std::size_t(quest)];
    // Siege on Harrogath's record (0x723d24) with bit 1 goes straight to its log state's line, 4 when there's none
    // (0x4a1a43), done or not.
    const bool siege_due = quest == 35 && bit1;
    if (siege_due && log_state == 0) log_state = 4;
    if (bit0 && !siege_due) {                                               // done: 13 in this game, 11 before
        log_state = b13 ? 13 : 11;
        return entry(rec[std::size_t(2 * log_state + 1)], rec[1], flag(12) ? 1 : 0, log_state, false);
    }
    if (quest == 14 && !b13) {                                // the Seven Tombs' own case (record 0x723a64)
        const bool summoner = d2d::rules::quest::bit(quest_bits, 12, 0) || d2d::rules::quest::bit(quest_bits, 12, 13);
        const int tomb = summoner && log_state == 1 ? 7 : flag(3) ? 5 : flag(4) ? 6 : 0;
        if (tomb) return entry(rec[std::size_t(2 * tomb + 1)], rec[std::size_t(2 * tomb + 2)], 3, tomb, false);
    }
    if (!siege_due && b13 && bit1 && rec[2] != 0xffff) {      // the reward's due
        log_state = rec[2] + 1;
        return entry(rec[std::size_t(2 * log_state + 1)], rec[std::size_t(2 * log_state + 2)], 3, log_state, true);
    }
    if (!siege_due && bit1 && flag(15)) {
        // State 10 (0x4a1cf9), but Prison of Ice (37) 5 without bit 8, 6 with 8 and not 9; Betrayal of Harrogath
        // (38) 4, 5 with bit 4; Hell's Forge (27) shown as done (1).
        const int state = quest == 37 ? (!flag(8) ? 5 : !flag(9) ? 6 : 10) : quest == 38 ? (flag(4) ? 5 : 4) : 10;
        const int line = rec[std::size_t(2 * state + 1)];
        return line == 3725 ? QuestText{} : entry(line, rec[std::size_t(2 * state + 2)], quest == 27 ? 1 : 3, state, false);
    }
    if (log_state == 0)
        return (game(13) || game(15)) && !b13 && !bit1 ? entry(3729 + quest_state.multiplayer, 3725, 3, -1, false) : QuestText{};
    if (log_state > 13) return {};
    if (quest == 1) {                                       // the Den (name 3714): its count
        QuestText text = entry(rec[std::size_t(2 * log_state + 1)], rec[std::size_t(2 * log_state + 2)], log_state == 13 ? (flag(12) ? 1 : 0) : 3, log_state, true);
        if (log_state == 3 || log_state == 4) { if (quest_state.den_left >= 2) text.count = quest_state.den_left; else text.string = 3739; }
        return text;
    }
    int line = rec[std::size_t(2 * log_state + 1)];
    if ((!b13 && !bit1 && game(13)) || flag(14)) line = 3729 + quest_state.multiplayer;   // "done by another player"
    else if (line == 3727 && !quest_state.multiplayer) line = 3729;
    // Rescue on Mount Arreat's line 22624 ("Rescue %d more Soldiers ...", quest name 0x585e) prints its count
    // ([0x7bf2ac], 0x4a2016: FUN_005269d0); a count of 0 shows 3729 (0xe91) in its place.
    if (line == 22624 && quest_state.arreat_left == 0) line = 3729;
    QuestText text = entry(line, rec[std::size_t(2 * log_state + 2)], log_state == 13 ? (flag(12) ? 1 : 0) : 3, log_state, true);
    if (line == 22624) text.count = quest_state.arreat_left;
    return text;
}

// The quest log's acts (FUN_004a2220): an act's tab is there once the act
// before it is over (quests 7, 15, 23, 26 done; the fifth only in the
// expansion); a tab asked for that isn't falls back to the last that is.
bool quest_act_open(const QuestBits& quest_bits, int act, bool expansion) {
    static constexpr std::array<int, 5> kActDone = { 0, 7, 15, 23, 26 };
    if (act <= 0) return act == 0;
    return act < 5 && (act < 4 || expansion) && quest::bit(quest_bits, kActDone[std::size_t(act)], 0);
}

int quest_log_act(const QuestBits& quest_bits, int act) {
    act = act > 4 ? 0 : act;
    while (act > 0 && !quest_act_open(quest_bits, act, true)) --act;
    return act;
}

int quest_log_pick(const std::vector<QuestLogPick>& entries, int pending, int remembered) {
    if (pending >= 0) return pending;
    int listed = 0, under_way = -1;
    for (const auto& entry : entries) {
        if (entry.fresh || entry.shown == 0) return entry.slot;
        if (entry.shown == 3 && under_way < 0) under_way = entry.slot;
        ++listed;
    }
    if (!listed) return -1;
    return remembered >= 0 ? remembered : under_way;
}

// A message below row 100's (164) is looked for in rows 0..99, any other in
// rows 100 on, so 164 is found at row 100 (bugs.md 46: the old reading,
// 0xe8c, was wrong; tools/emu/quest_name.py).
int quest_name(int message) {
    struct Run { int first, last, name; };
    static constexpr std::array<Run, 32> kRuns{ {
        { 64, 80, 3714 }, { 81, 96, 3715 }, { 97, 126, 3717 }, { 127, 145, 3718 }, { 146, 165, 3716 }, { 166, 184, 3719 },
        { 304, 334, 923 }, { 335, 339, 924 }, { 340, 372, 925 }, { 373, 395, 926 }, { 397, 407, 926 }, { 408, 429, 927 }, { 430, 452, 928 },
        { 527, 542, 933 }, { 543, 548, 931 }, { 549, 570, 930 }, { 571, 593, 932 }, { 594, 627, 934 }, { 628, 635, 935 }, { 637, 663, 935 },
        { 670, 677, 937 }, { 678, 680, 939 }, { 681, 685, 938 }, { 20000, 20001, 938 }, { 20002, 20002, 22641 }, { 20077, 20095, 22618 },
        { 20096, 20115, 22622 }, { 20116, 20136, 22627 }, { 20137, 20137, 22633 }, { 20139, 20152, 22633 }, { 20153, 20168, 22637 }, { 20169, 20180, 22641 } } };
    const auto run = std::ranges::find_if(kRuns, [&](const Run& entry) { return message >= entry.first && message <= entry.last; });
    return run != kRuns.end() ? run->name : 0xe8c;
}

const FindLine* find_line(int level) {
    for (const auto& row : kFindLines)
        if (std::ranges::find(row.levels, level) != row.levels.end() && level != 0) return &row;
    return nullptr;
}

// An act 1 .. 5 record's per-player send callback (FUN_00544300's fn): FUN_0058fbe0, FUN_00590830, FUN_005912e0,
// FUN_005920d0 and FUN_00595b20 (act 1), FUN_005988b0, FUN_00599f50, FUN_0059ad50, FUN_0059bcb0 and FUN_0059c650
// (act 2), FUN_005b7340, FUN_005b8bf0, FUN_005b9e70, FUN_005baf70 and FUN_005bc210 (act 3) send unless done or closed
// and FUN_005b3940, FUN_005b4e40 and FUN_005b59c0 (act 4), FUN_00586c80, FUN_005879d0, FUN_00588eb0,
// FUN_0058aea0, FUN_0058be20 and FUN_0058d770 (act 5) send unless done or closed (bit 0 or 15) without bit 13 or
// 14; a1q5's FUN_00594830 reads no bit 15 (TowerQuest::log_goes_to), a3q2's FUN_005b7f90 (word 0x12) no bit 13
// or 14. tools/emu/quest_log_sends.py.
bool quest_log_goes_to(const QuestBits& quest_bits, int quest) {
    if (quest == TowerQuest::kQuest) return TowerQuest::log_goes_to(quest_bits);
    const bool shut = quest::bit(quest_bits, quest, 0) || quest::bit(quest_bits, quest, 15);
    if (quest == 0x12) return !shut;
    return !shut || quest::bit(quest_bits, quest, 13) || quest::bit(quest_bits, quest, 14);
}

// Of the first player's +0xd4 joins (FUN_00546270, quests.md "Joins") two send a log (FUN_00544300 flag 1, so
// FUN_005537d0 runs the record's per-player callback): a2q3's FUN_0059a5d0 with quest 11 bit 2 and neither bit 0
// nor 1 calls FUN_0059a570, whose FUN_0059a350 sends log 1 (0x59a364) before the join sets the record's own log
// (2 with bit 3 or 4); a5q4's FUN_0058b990 with its record open (+9) and quest 38 bit 1 clear sends log 2 with
// bit 3 (0x58ba3a), else log 1 with bit 2 (0x58ba86). Every other +0xd4 only writes its record's log (+0xb:
// LAB_00590690's 0x5906dd) or none, and the +0xd8s that send (a3q1's 0x5b7c05, a3q4's 0x5baa5a) go to every
// player as the World's own sends.
auto join_log_sends(const QuestBits& quest_bits, bool betrayal_open) -> QuestLogStates {
    QuestLogStates sent{};
    constexpr int kTaintedSun = TaintedSunQuest::kQuest, kBetrayal = 0x26;   // BetrayalQuest::kQuest (quests_act5.hpp)
    if (!quest::bit(quest_bits, kTaintedSun, 0) && !quest::bit(quest_bits, kTaintedSun, 1) && quest::bit(quest_bits, kTaintedSun, 2))
        sent[kTaintedSun] = 1;
    if (betrayal_open && !quest::bit(quest_bits, kBetrayal, 1)) {
        if (quest::bit(quest_bits, kBetrayal, 3)) sent[kBetrayal] = 2;
        else if (quest::bit(quest_bits, kBetrayal, 2)) sent[kBetrayal] = 1;
    }
    for (int quest = 1; quest < int(sent.size()); ++quest)
        if (sent[std::size_t(quest)] != 0 && !quest_log_goes_to(quest_bits, quest)) sent[std::size_t(quest)] = 0;
    return sent;
}

}  // namespace d2d::rules
