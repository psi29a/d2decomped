// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of arcane.hpp's functions; their notes are in the header.
#include "arcane.hpp"

#include <level_ids.hpp>
#include <quest.hpp>

#include <vector>

namespace d2d::rules {

const std::vector<ArcaneQuest::E> ArcaneQuest::kBlocks[6] = {
    { { kDrognan, 373, true } },
    { { kDrognan, 373, false }, { kJerhyn, 377, true } },
    { { 176, 380, false }, { 175, 381, false }, { 198, 375, false }, { 199, 376, false }, { kDrognan, 383, false }, { 202, 382, false },
      { 244, 378, false }, { kJerhyn, 377, false }, { 210, 384, false }, { 200, 379, false }, { 178, 374, false } },
    { { 176, 393, false }, { 175, 394, false }, { 198, 387, false }, { 199, 385, false }, { kDrognan, 388, false }, { kJerhyn, 386, false },
      { 202, 389, false }, { 244, 395, false }, { 210, 392, false }, { 200, 391, false }, { 178, 390, false } },
    { { 176, 406, true }, { 175, 403, true }, { 198, 397, true }, { 199, 400, true }, { kJerhyn, 398, true }, { kDrognan, 399, true },
      { 202, 405, true }, { 244, 407, true }, { 210, 402, true }, { 200, 401, true }, { 178, 404, true } },
    { { 175, 403, false }, { 198, 397, false }, { 199, 400, false }, { kJerhyn, 398, false }, { kDrognan, 399, false }, { 202, 405, false },
      { 244, 407, false }, { 210, 402, false }, { 200, 401, false }, { 178, 404, false } },
};

// A joined client's palace guard on his "!" (S->C 0x8a, FUN_004b3380):
// "Halt" (Sounds.txt 3983 guard_halt) with no talk open (FUN_004b1620,
// a talk with anyone), the player's bits 8 and 1 both clear
// (FUN_0065c310) and no harem blocker (object 318) in mode 2.
auto ArcaneQuest::guard_halts(bool talk_open, const QuestBits& quest_bits, bool harem_open) -> bool {
    return !talk_open && !harem_open && !quest::bit(quest_bits, kQuest, 8) && !quest::bit(quest_bits, kQuest, 1);
}

// The Horadric Staff made (FUN_0059b660): open, log 0 -> 1 (flag 1, 0x59b6b0).
auto ArcaneQuest::staff_made(QuestBits& quest_bits) -> void {
    if (!open) { let_in(quest_bits); return; }
    if (state == 0) quest::state_to(state, 1);
    if (log == 0) { log = 1; news = true; }
}

// The player joins (FUN_0059b530).
auto ArcaneQuest::join(const QuestBits& quest_bits, QuestBits& game_bits, bool has_staff) -> void {
    auto bit = [&](int index) { return quest::bit(quest_bits, kQuest, index); };
    if (bit(0) || bit(15)) open = false;
    if (quest::bit(quest_bits, 11, 0)) { guard_in = true; guard_state = 2; }
    if (bit(0) || bit(1)) { quest::set(game_bits, kQuest, 13); guard_state = 2; guard_in = true; return; }
    if (has_staff) { log = 1; state = 1; }
    bool under_way = true;
    if (bit(5)) { log = 4; state = 4; }
    else if (bit(4)) { log = 3; state = 4; }
    else if (bit(3)) { log = 3; state = 3; }
    else if (bit(2)) { log = 2; state = 2; }
    else under_way = false;
    if (under_way || quest::bit(quest_bits, 10, 0)) { guard_state = 2; guard_in = true; }
}

// The "!" (FUN_0059aca0).
auto ArcaneQuest::alert(const QuestBits& quest_bits, int npc) const -> bool {
    if (quest::bit(quest_bits, kQuest, 0)) return false;
    if (npc == kGuard) {
        if (quest::bit(quest_bits, kQuest, 1)) return false;
        if (guard_state == 0) return !quest::bit(quest_bits, kQuest, 7);
        return guard_state == 2 && guard_new && !quest::bit(quest_bits, kQuest, 8);
    }
    if ((npc == kDrognan && state == 1) || (npc == kJerhyn && state == 2)) return !quest::bit(quest_bits, kQuest, 1);
    return false;
}

// The player heard `string` from `npc` (FUN_0059af50). True: the
// journal's 396 heard in its room: the way to the Canyon opens there
// (FUN_0056d130: object 60 to level 46), once; the game's bit 13. The
// journal's log 5 is flag 0 (0x59b07f), Jerhyn's log 3 flag 1 (0x59b199).
auto ArcaneQuest::said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string, int player_room, int player) -> bool {
    if (npc == kGuard) {
        if (string == 186) quest::set(quest_bits, kQuest, 7);
        else if (string >= 187 && string <= 189) quest::set(quest_bits, kQuest, 8);
        return false;
    }
    if (string >= kThanksFirst && string <= kThanksLast && quest::bit(quest_bits, kQuest, 1)) {
        quest::set(quest_bits, kQuest, 1, false);
        rewarded.add(player);
    }
    if (string == kJournal) {
        if (open && log < 5) log = 5;
        if (!portal_made && player_room == journal_room && journal_room >= 0) {
            portal_made = true;
            quest::set(game_bits, kQuest, 13);
            return true;
        }
        return false;
    }
    if (npc == kDrognan && string == kToJerhyn) { quest::state_to(state, 2); pending = true; let_in(quest_bits); }
    if (npc == kJerhyn && string == kToPalace) { quest::state_to(state, 3); log = 3; news = true; mark(quest_bits); }
    return false;
}

// The talk with `npc` closed (LAB_0059ae60): Drognan's after his 373, log 2 (flag 1, 0x59ae8e).
auto ArcaneQuest::talk_closed(QuestBits& quest_bits, int npc) -> void {
    if (npc != kDrognan || !pending) return;
    log = 2; pending = false; news = true;
    mark(quest_bits);
}

// The player went from `from` to `dest` (FUN_0059f0c0): into the Sanctuary under log 4, log 4 (flag 1, 0x59f110).
auto ArcaneQuest::enter(QuestBits& quest_bits, int from, int dest, int player) -> void {
    if (dest == kSanctuary) {
        const bool before = state <= 3;
        if (before) quest::state_to(state, 4);
        if (log < 4) { log = 4; news = true; }
        else if (!before) return;
        mark(quest_bits);
        return;
    }
    if (dest == kHarem) { quest::set(quest_bits, kQuest, 8); quest::set(quest_bits, kQuest, 7); }
    if (from == level_ids::kLutGholein) {
        rewarded.remove(player);                     // FUN_00545310
        if (!quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1) && state == 3) { quest::state_to(state, 4); mark(quest_bits); }
    }
}

// Horazon's Journal read (OperateFn 42, FUN_0059b970): its 396 to the
// player (FUN_005456a0), its room kept. True: open and not done, now
// state 5; each player then takes their credit (journal_credit).
auto ArcaneQuest::journal(int room) -> bool {
    journal_room = room;
    if (!open || state == 5) return false;
    quest::state_to(state, 5);
    return true;
}

// A player's credit at the first read: in the Sanctuary without bit 0 /
// 1, 13, 1, 0 (their 2..11 cleared, then 8, 7: FUN_0059b3f0); else bit
// 14 (LAB_0059b320).
auto ArcaneQuest::journal_credit(QuestBits& quest_bits, bool in_sanctuary) -> void {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return;
    if (in_sanctuary) {
        for (const int bit : { 13, 1, 0 }) quest::set(quest_bits, kQuest, bit);
        for (int bit = 2; bit < 12; ++bit) quest::set(quest_bits, kQuest, bit, false);
        quest::set(quest_bits, kQuest, 8);
        quest::set(quest_bits, kQuest, 7);
    } else quest::set(quest_bits, kQuest, 14);
}

void ArcaneQuest::mark(QuestBits& quest_bits) const {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return;
    if (state == 2) quest::set(quest_bits, kQuest, 2);
    if (state == 3) quest::set(quest_bits, kQuest, 3);
    if (state == 4 && (log == 2 || log == 3)) quest::set(quest_bits, kQuest, 4);
    if (state == 4 && log == 4) quest::set(quest_bits, kQuest, 5);
}

void ArcaneQuest::let_in(QuestBits& quest_bits) {
    guard_in = true;
    if (guard_state == 0) guard_new = true;
    guard_state = 2;
    mark(quest_bits);
}

}  // namespace d2d::rules
