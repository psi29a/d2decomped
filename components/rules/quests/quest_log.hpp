// SPDX-License-Identifier: GPL-3.0-or-later
// The quest log: each quest's text and picture, and when its state is sent
// (docs/research/re/quests.md).
#pragma once

#include <quest.hpp>

#include <array>
#include <cstdint>
#include <vector>

namespace d2d::rules {

// The quest log (client side, QuestLog.cpp).
// What the log says about a quest (FUN_004a1950): its record (0x7237a4 on,
// 64 bytes a quest: name, the message to replay once done, the reward's
// state - 1 (-1 none), then {string, message} a log state: state s at
// [2s + 1], [2s + 2]; 3725 none), by the log state the server sent (s), the
// player's flags and the game's (FUN_004b32e0). `shown` (+0x266): 0 done,
// its animation still to play (bit 12 clear), 1 done, 2 hidden, 3 shown.
// The Den's states 3 / 4 add the count ("Monsters remaining: " N, 3739 for
// one or none).
inline constexpr std::array<std::array<std::uint16_t, 29>, 27> kQuestLogRecords = { {
    { 3714, 76, 4, 3735, 64, 3736, 64, 3737, 64, 3738, 64, 3740, 64, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725,
      3740, 64, 3728, 3725, 3727, 3725, 3726, 64 },
    { 3715, 92, 2, 3741, 81, 3742, 81, 3743, 81, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725,
      3743, 81, 3728, 3725, 3727, 3725, 3726, 81 },
    { 3716, 163, 0xffff, 3755, 146, 3756, 146, 3733, 146, 3732, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725,
      3757, 163, 3728, 3725, 3727, 3725, 3726, 146 },
    { 3717, 123, 0xffff, 3744, 97, 3745, 97, 3746, 97, 3747, 97, 3748, 97, 3749, 97, 3734, 97, 3725, 3725, 3725, 3725,
      3750, 97, 3728, 3725, 3727, 3725, 3726, 97 },
    { 3718, 127, 0xffff, 3751, 127, 3754, 127, 3752, 127, 3753, 127, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725,
      3725, 3725, 3728, 3725, 3727, 3725, 3726, 127 },
    { 3719, 184, 9, 3758, 166, 3759, 166, 3761, 166, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725,
      3760, 166, 3728, 3725, 3727, 3725, 3726, 184 },
    // Act 2's, quests 9..14 (0x723b24 on).
    { 923, 334, 2, 941, 304, 942, 304, 943, 304, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725,
      943, 3725, 3728, 3725, 3727, 3725, 3726, 304 },
    { 924, 339, 0xffff, 944, 3725, 945, 335, 946, 338, 948, 3725, 947, 339, 947, 3725, 3725, 3725, 3725, 3725, 3730, 3725,
      947, 3725, 3728, 3725, 3727, 3725, 3726, 339 },
    { 925, 3725, 0xffff, 950, 3725, 951, 3725, 952, 348, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725,
      952, 3725, 3728, 3725, 3727, 3725, 3726, 3725 },
    { 926, 3725, 0xffff, 954, 3725, 953, 373, 953, 377, 955, 377, 956, 396, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725,
      956, 396, 3728, 396, 3727, 3725, 3726, 396 },
    { 927, 3725, 0xffff, 957, 3725, 958, 3725, 3726, 3725, 959, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725,
      959, 3725, 3728, 3725, 3727, 3725, 3726, 3725 },
    { 928, 442, 4, 960, 430, 962, 431, 11030, 431, 964, 431, 965, 302, 966, 442, 961, 396, 3729, 3725, 3730, 3725,
      965, 3725, 3728, 3725, 3727, 3725, 3726, 442 },
    // Act 3, quests 17..22 (0x723ae4).
    { 930, 564, 0xffff, 968, 549, 969, 549, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3730, 3725, 3729, 3725,
      3725, 3725, 3728, 3725, 3727, 3725, 3726, 3725 },
    { 931, 548, 0xffff, 970, 543, 971, 543, 972, 543, 973, 543, 974, 543, 975, 548, 976, 3725, 3725, 3725, 3725, 3725,
      3725, 3725, 3728, 3725, 3727, 3725, 3726, 3725 },
    { 932, 587, 0xffff, 993, 3725, 977, 571, 978, 571, 979, 571, 980, 587, 981, 587, 3730, 3725, 3729, 3725, 3725, 3725,
      3725, 3725, 3725, 3725, 3728, 3725, 3727, 3725 },
    { 933, 3725, 4, 982, 3725, 983, 527, 984, 529, 985, 531, 986, 534, 3729, 3725, 3730, 3725, 3725, 3725, 3725, 3725,
      986, 534, 3728, 3725, 3727, 3725, 3726, 3725 },
    { 934, 3725, 3, 994, 3725, 987, 594, 988, 594, 989, 594, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725,
      989, 594, 3728, 626, 3727, 3725, 3726, 626 },
    { 935, 3725, 4, 995, 3725, 990, 628, 991, 628, 992, 628, 935, 628, 3729, 3725, 3730, 3725, 3725, 3725, 3725, 3725,
      3728, 3725, 3728, 3725, 3727, 3725, 3726, 3725 },
    // Act 4, quests 25..27 (0x723c64 on; record 12, 929, at 0x723aa4 is no quest's).
    { 937, 675, 0xffff, 996, 670, 997, 670, 998, 670, 999, 675, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725,
      999, 3725, 3728, 3725, 3727, 3725, 3726, 676 },
    { 938, 3725, 0xffff, 1004, 681, 1005, 681, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725,
      3725, 3725, 3728, 3725, 3727, 3725, 3726, 3725 },
    { 939, 3725, 0xffff, 1000, 678, 1001, 678, 1002, 678, 1000, 679, 3725, 3725, 3729, 3725, 3730, 3725, 3725, 3725, 3725, 3725,
      3728, 3725, 3728, 3725, 3727, 3725, 3726, 3725 },
    // Act 5, quests 35..40 (0x723d24 on).
    { 22618, 3725, 0xffff, 22619, 20077, 22620, 20077, 22621, 20077, 21786, 20090, 3725, 3725, 3729, 3725, 3730, 3725, 3725, 3725, 3725, 3725,
      21786, 20090, 3728, 3725, 3727, 3725, 3726, 3725 },
    { 22622, 3725, 0xffff, 22623, 20096, 22624, 20104, 22625, 20096, 22626, 20096, 21789, 20096, 3729, 3725, 3730, 3725, 3725, 3725, 3725, 3725,
      22625, 20096, 3728, 3725, 3727, 3725, 3726, 3725 },
    { 22627, 3725, 0xffff, 22628, 20116, 21788, 20116, 22629, 20116, 22630, 20116, 22631, 20116, 22632, 20116, 3730, 3725, 3725, 3725, 3725, 3725,
      22631, 20116, 3728, 3725, 3727, 3725, 3726, 3725 },
    { 22633, 3725, 0xffff, 22634, 20137, 21787, 20137, 22635, 20137, 22636, 20137, 21790, 20148, 3729, 3725, 3730, 3725, 3725, 3725, 3725, 3725,
      21790, 3725, 3728, 3725, 3727, 3725, 3726, 3725 },
    { 22637, 3725, 3, 22638, 20153, 22639, 20153, 22640, 20002, 22639, 20002, 3725, 3725, 3729, 3725, 3730, 3725, 3725, 3725, 3725, 3725,
      22639, 20002, 3728, 3725, 3727, 3725, 3726, 3725 },
    { 22641, 3725, 0xffff, 21792, 20169, 21881, 20169, 22643, 20169, 22644, 20169, 22645, 20169, 3725, 3725, 3725, 3725, 3725, 3725, 3725, 3725,
      3728, 3725, 3728, 3725, 3727, 3725, 3726, 3725 },
} };

// Whether the World sends a quest's log state itself, at its record's own FUN_00544300 flag-1 sites (each one
// FUN_00544190 -> S->C 0x5d, ev::QuestNews), so the client doesn't read a change in the View's log for one.
// Since 9817e18b, a2q2's pickup-only FUN_00599a30 send is an event too. The rest are act 1's 1 .. 6, act 2's 9
// and 11 .. 14, act 3's 0x11 .. 0x16 (a3q2's 0x12: its talk-close log 1, KhalimQuest::talk_closed, and its
// pickups, World::item_event -> FUN_005b81c0), a4q2 .. a4q4
// (0x19 Izual, 0x1a Terror's End, 0x1b Hellforge) and act 5's 0x23 .. 0x28. A4q1's 0x18 keeps the View's change.
[[nodiscard]] constexpr bool quest_log_sent_by_event(int quest) {
    return (quest >= 0x1 && quest <= 0x6) || (quest >= 0x9 && quest <= 0xe) || (quest >= 0x11 && quest <= 0x16)
        || (quest >= 0x19 && quest <= 0x1b) || (quest >= 0x23 && quest <= 0x28);
}

// Whether an act 1 .. 5 record's log send (FUN_00544300 flag 1) reaches a player, by their bits: the record's per-player callback.
[[nodiscard]] bool quest_log_goes_to(const QuestBits& quest_bits, int quest);

// The log states a join sends the game's first player before the act test (FUN_00546270's +0xd4s: a2q3's and
// a5q4's), 0 for the rest; `betrayal_open` a5q4's record +9.
[[nodiscard]] QuestLogStates join_log_sends(const QuestBits& quest_bits, bool betrayal_open);

// `state` is what the picker keeps as the quest's last shown state
// (0x7bf380, -1 left as it was); `marks` when a change of it is news (+0x263:
// the open log picks that quest, FUN_004a3220).
struct QuestText { int string = 0, count = -1, speech = 0, shown = 2, state = -1; bool marks = false; };

struct QuestState {
    QuestLogStates log{};                  // the log state the server sent, by quest (the view's quest_log)
    QuestGameFlags game{};                 // the game's quest flags (the view's game_quests)
    int den_left = 0;                      // DAT_007bf2a4
    int arreat_left = 0;                   // DAT_007bf2ac: Rescue on Mount Arreat's soldiers left
    bool multiplayer = false;              // DAT_007a0610 != 0: any game type but single player's (a joined game)
};

QuestText quest_text(const d2d::rules::QuestBits& quest_bits, int quest, const QuestState& quest_state);

// The quest log's acts.
[[nodiscard]] bool quest_act_open(const QuestBits& quest_bits, int act, bool expansion);

[[nodiscard]] int quest_log_act(const QuestBits& quest_bits, int act);

// Which quest the log opens on in a tab (FUN_004a3220): the one the Quest
// Log button was for (`pending`), else, in the table's order, the first
// with news (QuestText::marks with a changed state) or its done animation
// to play; else the one last clicked in this tab (`remembered`), else the
// first under way (shown 3). -1 none.
struct QuestLogPick { int slot = -1, shown = 2; bool fresh = false; };

[[nodiscard]] int quest_log_pick(const std::vector<QuestLogPick>& entries, int pending, int remembered);

// The quest a message is about, for the Talk submenu's label (FUN_0049f910):
// its name's string id from the {u16 message, u16 name} table at 0x722678
// (0x20f rows, as runs here), else 0xe8c.
[[nodiscard]] int quest_name(int message);

// The class's "find" lines (the client's FUN_004cc270, rows at 0x72a2c4):
// the first time in a game the player is in one of a row's levels, the
// line, while the row's quest is still to do (FUN_004a4180). `quest` is
// the flag word, the row's quest id through 0x723f38.
struct FindLine {
    std::array<int, 6> levels;   // 0-terminated
    int quest;
    const char* line;            // <class>_<line>
    int event;                   // its unit sound event
};

inline constexpr std::array<FindLine, 14> kFindLines{ {
    { { 17 }, 2, "act1_find_burial", 0x26 },
    { { 34, 35, 36, 37 }, 6, "act1_find_catacombs", 0x28 },
    { { 8 }, 1, "act1_find_den", 0x29 },
    { { 29, 30, 31 }, 6, "act1_find_jail", 0x2a },
    { { 26, 27 }, 3, "act1_find_monastery", 0x2b },
    { { 20, 21, 22, 23, 24, 25 }, 5, "act1_find_tower", 0x2c },
    { { 38 }, 6, "act1_find_tristram", 0x2e },
    { { 2, 3, 4, 5, 6, 7 }, 1, "act1_find_wilderness", 0x2f },
    { { 74 }, 13, "act2_find_arcane", 0x37 },
    { { 58 }, 14, "act2_find_clawviper", 0x38 },
    { { 110 }, 35, "act5_find_wilderness", 0x4c },
    { { 120 }, 39, "act5_find_mountaintop", 0x4e },
    { { 121 }, 38, "act5_find_nihlathak", 0x4d },
    { { 132 }, 40, "act5_find_worldstone", 0x4f },
} };

// The row whose levels hold `level`, or none.
[[nodiscard]] const FindLine* find_line(int level);

}  // namespace d2d::rules
