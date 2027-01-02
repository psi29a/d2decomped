// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests.md.
#pragma once

#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <quest.hpp>

#include <vector>

namespace d2d::rules {

// The Arcane Sanctuary (a2q4.cpp, the record at FUN_0059f2a0): quest 12.
// Open once the Tainted Sun's done (the chain) or the staff's made
// (FUN_0059b660); Drognan (373) sends the player to Jerhyn, Jerhyn (377)
// to the palace; the guard (331) stands aside then; Horazon's Journal in
// the Sanctuary (OperateFn 42) finishes it and its 396 opens the way to the
// Canyon of the Magi. Bits: 0 done, 1 reward due, 2..5 under way (the
// mark), 7 / 8 the guard's two lines heard, 13 took part, 14 by others,
// 15 closed.
// The journal credits each player in the Sanctuary (World::operate). The
// palace door's mode (data+0x38) and Jerhyn's moves are show_palace's.
struct ArcaneQuest {
    static constexpr int kQuest = 12, kDrognan = monster_ids::kDrognan, kJerhyn = monster_ids::kJerhyn, kGuard = monster_ids::kPalaceGuard;
    static constexpr int kSanctuary = level_ids::kArcaneSanctuary, kHarem = 50, kCanyon = level_ids::kCanyonOfTheMagi;
    static constexpr int kToJerhyn = 373, kToPalace = 377, kJournal = 396, kThanksFirst = 397, kThanksLast = 407;
    bool open = true;          // +9
    int state = 0;             // +0xc: 1 open, 2 Drognan told, 3 Jerhyn told, 4 in the Sanctuary, 5 the journal read
    int log = 0;               // +0xb
    bool guard_in = false;     // data+0xe: the guard lets the player by
    int guard_state = 0;       // data+0x40: 2 once he has
    bool guard_new = false;    // data+0x46: his second line is news
    bool pending = false;      // data+4: Drognan spoke, the log waits for the talk to close
    int journal_room = -1;     // data+8: the journal's room (the Sanctuary's)
    bool portal_made = false;  // data+0x16
    bool news = false;         // the log sent to each player (FUN_00544300 flag 1, FUN_0059ad50) since the World last took it
    quest::Players rewarded;

    // A player's bits for the state (LAB_0059adb0).
    void mark(QuestBits& quest_bits) const;
    // A joined client's palace guard on his "!".
    [[nodiscard]] static bool guard_halts(bool talk_open, const QuestBits& quest_bits, bool harem_open);
    static constexpr int kGuardHalt = 3983, kHaremBlocker = 318;
    // The guard stands aside (FUN_0059aef0).
    void let_in(QuestBits& quest_bits);
    // The chain reached it (LAB_0059b500): open; it passes on (+0x10 13).
    bool chain() { if (state == 0 && open) quest::state_to(state, 1); return true; }
    // The Horadric Staff made.
    void staff_made(QuestBits& quest_bits);
    // The player joins.
    void join(const QuestBits& quest_bits, QuestBits& game_bits, bool has_staff);
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const { return quest_log(quest_bits, kQuest, state, log, 5); }
    // What `npc` says (FUN_0059b1c0): blocks at 0x73a638 by the state
    // (0x738d44: -1, 0, 1, 2, 3, 4); the guard: 186 till he lets the player
    // by, then one of 187..189 on the quest seed.
    struct E { int npc, string; bool greet; };
    static const std::vector<E> kBlocks[6];
    // `roll`: the quest seed's next step, drawn only for the guard's line.
    template <class Roll>
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, Roll&& roll, int player) const {
        if (npc == kGuard) return { { guard_in ? 187 + int(roll() % 3) : 186, true } };
        int block = -1;
        if (quest::bit(quest_bits, kQuest, 1)) block = 4;
        else if (rewarded.has(player)) block = 5;
        else if (state != 0 && open && !quest::bit(quest_bits, kQuest, 0) && !(state > 4 && !quest::bit(quest_bits, kQuest, 13))) block = state - 1;
        std::vector<QuestMsg> out;
        if (block >= 0 && block < 6)
            for (const auto& entry : kBlocks[block]) if (entry.npc == npc) out.push_back({ entry.string, entry.greet });
        return out;
    }
    // The "!".
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc) const;
    // The player heard `string` from `npc`.
    bool said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string, int player_room, int player);
    // The talk with `npc` closed.
    void talk_closed(QuestBits& quest_bits, int npc);
    // The player went from `from` to `dest`.
    void enter(QuestBits& quest_bits, int from, int dest, int player);
    // Horazon's Journal read: its 396 to the player, its room kept.
    bool journal(int room);
    // A player's credit at the first read: in the Sanctuary without bit 0 / 1, 13, 1, 0; else bit 14.
    static void journal_credit(QuestBits& quest_bits, bool in_sanctuary);
};

}  // namespace d2d::rules
