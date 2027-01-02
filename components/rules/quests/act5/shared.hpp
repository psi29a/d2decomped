// SPDX-License-Identifier: GPL-3.0-or-later
// Act 5's quests (docs/research/re/quests-act5.md): Siege on Harrogath
// (a5q1, Shenk), Rescue on Mount Arreat (a5q2, the prisoners), Prison of
// Ice (a5q3, Anya), Betrayal of Harrogath (a5q4, Nihlathak). One player's
// view of each record; World (world/quests/act5.cpp) runs them at its quest
// hooks. The log (+0xb) moves where the records call FUN_00544300; `news`
// is its flag 1 (the log sent again).
#pragma once

#include <quest.hpp>

#include <vector>

namespace d2d::rules {

namespace act5_detail {
// The town's NPCs (MonStats hcIdx): Larzuk, Drehya (Anya), Malah,
// Nihlathak, Qual-Kehk, Cain; frozen Anya (drehyaiced); the prisoners
// (act5pow) and the cages' doors (prisondoor).
inline constexpr int kLarzuk = 0x1ff, kAnya = 0x200, kMalah = 0x201, kNihlathak = 0x202, kQualKehk = 0x203, kCain = 520;
inline constexpr int kFrozenAnya = 0x20f, kPrisoner = 0x216, kPrisonDoor = 0x1b2;
inline constexpr int kHarrogath = 109, kBloodyFoothills = 110, kFrigidHighlands = 111, kArreatPlateau = 112;
inline constexpr int kCrystallinePassage = 113, kFrozenRiver = 114, kNihlathaksTemple = 121, kHallsOfVaught = 124;
// The records' log callbacks (FUN_00586c80 and kin): the log goes to a
// player unless done (bit 0 or 15) without 13 / 14.
bool told(const QuestBits& quest_bits, int quest);
// FUN_0065c3e0: bits 2..11 cleared.
inline void clear_steps(QuestBits& quest_bits, int quest) { for (int bit = 2; bit <= 11; ++bit) quest::set(quest_bits, quest, bit, false); }
struct Entry { int npc, string; bool greet; };
std::vector<QuestMsg> block_for(const std::vector<Entry>& block, int npc);
// Each record's per-player marks of its state: 2 → bit 2, 3 → bit 3 (a5q1: bit 4 with the log at 2).
void mark(QuestBits& quest_bits, int quest, int state, bool four = false);
}  // namespace act5_detail

}  // namespace d2d::rules
