// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act5.md.
#pragma once

#include <act5/shared.hpp>
#include <quest.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <utility>
#include <vector>

namespace d2d::rules {

// Rescue on Mount Arreat (a5q2.cpp, word 0x24, record 0x20, FUN_00588510).
// State: 0 shut, 1 open (a5q1's chain), 2 Qual-Kehk told (20096) or a cage
// up, 3 the Highlands / Plateau, or out of Harrogath at 2; 5 rewarded
// (20110). Three cages (object 473, InitFn 62: FUN_005886a0) hold five
// prisoners each (act5pow 0x216, the Wussie think FUN_005ee3c0). A cage's
// door (prisondoor 0x1b2) broken frees the living prisoners within 15 of
// it (FUN_00588040); a player by them then has the cage's portal
// (object 189) open (FUN_005888d0), and they walk into it. Five prisoners dead
// fail it (log 12). The portal's opener, with every cage up and every
// prisoner dead or freed: 12 or more freed of the 15, bits 13 and 1, and 5
// / 6 / 7 for 15 / 14 / 12..13; Qual-Kehk pays three runes (two with bit 6,
// one with 7). Log: 1 told, 5 a caged prisoner by the player, 2 a portal
// with some still to free, 3 done, 12 failed, 13 rewarded.
struct RescueQuest {
    static constexpr int kQuest = 0x24, kQualKehk = act5_detail::kQualKehk, kPrisoner = act5_detail::kPrisoner, kDoor = act5_detail::kPrisonDoor;
    static constexpr int kTold = 20096, kReward = 20110, kCages = 3, kPerCage = 5, kFreeReach = 15, kFail = 5;
    // A caged prisoner's cry: S->C 0x8a {1, its id} to the nearest player
    // (0x5ee579), whose client plays wussie_help_me on it (FUN_004b3380,
    // class 0x216; 0x11fb, wussie_cheer_1, only for a unit whose 0xac named
    // an owner, FUN_004ae130 -> FUN_004ae150 from 0x45f3a3: no prisoner).
    static constexpr int kHelpMe = 0x11ff;
    static constexpr std::array<const char*, 3> kRunes{ "r07", "r08", "r09" };   // 0x732fec: Ral, Ort, Tal
    // A cage's portal: the dead door's subtile + 2 on x, as is; cells, the subtile's centre.
    static std::pair<float, float> portal_spot(int door_x, int door_y);
    bool open = true;
    int state = 0, log = 0;
    bool told_heard = false;       // data +0x84
    bool closed_hook = true;       // record +0xa8 (LAB_00587a30), cleared as a level change moves the log from 0
    struct Cage {
        bool raised = false;       // data +0x86 + n
        int x = 0, y = 0;          // data +0x8c + n * 8: the cage's spot, subtiles
        std::array<int, kPerCage> ids{ -1, -1, -1, -1, -1 };   // data +0xb0 + n * 20: its prisoners' unit ids
        int gone = 0;              // data +0x114 + n * 4: its prisoners dead or through the portal
        bool emptied = false;      // data +0x108 + n: five gone
        bool portal = false;       // data +0x10e + n: its portal opened (+0xf8 + n: made)
    };
    std::array<Cage, kCages> cages{};
    int made = 0;                  // data +0xa4: prisoners made
    int dead = 0;                  // data +0xa8: prisoners killed caged
    int freed = 0;                 // data +0xac: freed by their door
    std::vector<int> freed_ids;    // data +0x120, count +0x15c
    // Record +0x1c: the players paid in this game (FUN_00587b00), till they leave Harrogath (FUN_00588200)
    // or the game (LAB_00587f20); Qual-Kehk's talk to them is block 4 (FUN_00587d30).
    quest::Players paid;
    bool news = false;

    // A later player joins (+0xd8, LAB_00588450): their bit 4 cleared.
    static void join_more(QuestBits& quest_bits) { quest::set(quest_bits, kQuest, 4, false); }
    // The player joins: bit 4 cleared first.
    void join(QuestBits& quest_bits);
    // a5q1's chain (FUN_005883e0): 0 → 1.
    void opened() { if (open && state == 0) state = 1; }
    // A cage comes up at (x, y) subtiles: state 2 if under, the log 1 at 0 (under five dead); a slot of its own
    // (none when three are up or one's at that spot).
    int cage(int x, int y);
    void prisoner_made(int slot, int which, int id) { cages[std::size_t(slot)].ids[std::size_t(which)] = id; ++made; }
    // FUN_00587fc0: the cage holding the prisoner, -1 none.
    [[nodiscard]] int cage_of(int id) const;
    // `player`'s level change: into the Highlands / Plateau, or out of Harrogath (off `paid`; at 2 the state 3).
    void enter(QuestBits& quest_bits, int from, int into, int player);
    // A door broke: these living prisoners within 15 of it freed.
    void door_broken(QuestBits& quest_bits, const std::vector<int>& near_ids);
    // A prisoner died: one freed counts gone from its cage; one caged is dead (five fail it), and gone too.
    void prisoner_died(QuestBits& quest_bits, int id);
    // A freed prisoner went through its cage's portal (FUN_00588880).
    void went(int slot);
    // A caged prisoner with a player by it (FUN_00588dd0): log 5.
    void cried() { if (open && log != 5 && dead < kFail) { log = 5; news = true; } }
    // Its door broken, a player by it (FUN_005888d0): true when the cage's
    // portal is to open now; then the opener's bits.
    bool portal_due(int slot) const { return slot >= 0 && !cages[std::size_t(slot)].portal; }
    void portal_opened(QuestBits& quest_bits, int slot);
    // Qual-Kehk's talk closes: log 1 after 20096.
    void talk_closed(int npc);
    // Heard by `player` (FUN_00587b00): the runes paid (their count; `player` on `paid`) and whether the chain opens.
    struct Heard { int runes = 0; bool chain = false; };
    Heard said(QuestBits& quest_bits, int npc, int string, int player);
    // Blocks (0x733940 by 0x734270; FUN_00587d30).
    static const std::vector<act5_detail::Entry> kBlocks[6];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, int player) const;
    // The "!": Qual-Kehk, and every prisoner till it's done.
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc) const;
    // The log: the records' default (+0xe8 none; done at +0xd 4).
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const { return quest_log(quest_bits, kQuest, state, log, 4); }

private:
    // Five dead (FUN_00588040's tail): log 12, the others' bit 14 (FUN_00587f60).
    void failed(QuestBits& quest_bits);
public:
    // Every cage up and each prisoner made dead or freed (the last portal's test).
    [[nodiscard]] bool all_in() const { return made == dead + freed && std::ranges::all_of(cages, &Cage::raised); }
    // The soldiers left to rescue, the quest log's count (FUN_00588c50).
    [[nodiscard]] int left() const;
    // A party member's share of it, 12 or more freed: in act 5, neither done nor due: bits 13, 1 and 5 / 6 / 7
    // by the count.
    void party_share(QuestBits& quest_bits) const;
    static void someone_else(QuestBits& quest_bits);
};

}  // namespace d2d::rules
