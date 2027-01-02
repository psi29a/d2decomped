// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of tower.hpp's functions; their notes are in the header.
#include "tower.hpp"

#include <monster_ids.hpp>
#include <quest.hpp>
#include <quest_clock.hpp>

#include <vector>

namespace d2d::rules {

const std::vector<TowerQuest::E> TowerQuest::kBlocks[4] = {
    { { 265, 131, false }, { 154, 129, false }, { 148, 130, false }, { 155, 132, false }, { 150, 133, false }, { 147, 128, false } },
    { { 150, 134, false }, { 155, 136, false }, { 154, 137, false }, { 148, 138, false }, { 265, 135, false }, { 147, 139, false } },
    { { 150, 140, true }, { 155, 141, true }, { 265, 145, true }, { 154, 144, true }, { 148, 143, true }, { 147, 142, true } },
    { { 150, 140, false }, { 155, 141, false }, { 265, 145, false }, { 154, 144, false }, { 148, 143, false }, { 147, 142, false } },
};

// The player joins (LAB_00595860).
auto TowerQuest::join(const QuestBits& quest_bits) -> void {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 15)) { active = false; return; }
    if (quest::bit(quest_bits, kQuest, 4)) { state = 3; log = 1; }
    else if (quest::bit(quest_bits, kQuest, 6)) { state = 3; log = 4; }
    else if (quest::bit(quest_bits, kQuest, 5)) { state = 2; log = 3; }
    else if (quest::bit(quest_bits, kQuest, 3)) { state = 3; log = 1; }
    else if (quest::bit(quest_bits, kQuest, 2)) { state = 2; log = 1; }
}

// The Moldy Tome read (OperateFn 6, FUN_00594e70), then its message 127 (FUN_00594960),
// which runs the marks (LAB_00594890) over every player: here once the first
// read moved the log, the state being 2 by then.
auto TowerQuest::read_tome(QuestBits& quest_bits, int player) -> bool {
    if (state < 2) { quest::state_to(state, 2); if (log == 0) tome_early = true; }
    const int log_before = log;
    said(quest_bits, -1, kTome, player);
    return log != log_before;
}

// +0xa0 (FUN_00594c50): nothing with the record closed (+9).
auto TowerQuest::talk(const QuestBits& quest_bits, int npc, int player) const -> std::vector<QuestMsg> {
    const bool bit0 = quest::bit(quest_bits, kQuest, 0), b13 = quest::bit(quest_bits, kQuest, 13);
    if (!active || (bit0 && !b13)) return {};
    if (state > 3 && !due.has(player) && !told.has(player)) return {};
    int block = -1;
    if (due.has(player)) block = 2;
    else if (bit0) { if (!told.has(player)) return {}; block = 3; }
    else if (state >= 2 && state <= 5) block = state - 2;
    std::vector<QuestMsg> out;
    if (block >= 0)
        for (const auto& entry : kBlocks[block]) if (entry.npc == npc) out.push_back({ entry.string, entry.greet });
    return out;
}

// The balloon over `npc` (FUN_005952c0): the success talk's due, not
// with Warriv or Gheed.
auto TowerQuest::alert(const QuestBits&, int npc, int player) const -> bool {
    return due.has(player) && npc != monster_ids::kWarriv && npc != monster_ids::kGheed;
}

// The player went from level `from` to `dest` (FUN_00595010). True: the
// state moved, every player's bits to mark ("mark all").
auto TowerQuest::enter(const QuestBits& quest_bits, int from, int dest, int player) -> bool {
    if (active && dest == kTower) {
        if (state == 0) { quest::state_to(state, 2); log = 3; }                  // FUN_00595010: each sets the log with flag 1
        else if (state <= 3 && log == 1) log = 4;
        else return false;
        news = true;
        return true;
    }
    if (active && dest == kCellar) {
        if (state > 3 || log == 2) return false;
        quest::state_to(state, 3); log = 2;
        news = true;
        return true;
    }
    if (from == 1) {                               // out of town
        if (state == 2) { if (!quest::bit(quest_bits, kQuest, 0)) quest::state_to(state, 3); }
        else if (state == 5 && active) told.remove(player);        // FUN_00594740 (then rec+0xa = 0 once both lists are empty)
    }
    return false;
}

// The Countess died (FUN_00595710, once: rec+0xc0 is cleared). True:
// the player's kill for the quest (FUN_00594f10: in cellar 5 — bits 13
// and 0, the voice); elsewhere bit 14. The 7-tick timer starts.
// Called for each player in turn (FUN_00594f10's pass); the record's
// part once. All of it, d+0x118 too, only with +9 (0x59572a): a game
// whose first join had it done or closed makes no treasure (FUN_005954f0).
auto TowerQuest::killed(QuestBits& quest_bits, bool in_cellar, int player) -> bool {
    if (!active) return false;
    if (!dead) {
        dead = true;
        quest::state_to(state, 5);
        first_talk = true;
        log_in = quest_timer_steps(7);
    }
    if (quest::bit(quest_bits, kQuest, 0)) return false;
    if (!in_cellar) { quest::set(quest_bits, kQuest, 14); return false; }
    quest::set(quest_bits, kQuest, 13);
    quest::set(quest_bits, kQuest, 0);
    quest::set(quest_bits, kQuest, 1, false);
    due.add(player);
    return true;
}

void TowerQuest::mark(QuestBits& quest_bits) const {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return;
    if (state == 2) quest::set(quest_bits, kQuest, 2);
    if (state == 3 && log >= 1 && log <= 4) quest::set(quest_bits, kQuest, log + 2);
}

void TowerQuest::tick() {
    if (log_in > 0 && --log_in == 0 && state == 5) { log = 13; news = true; }   // Q05_TimerNotifyCompletion (0x5954c0): log 0xd, flag 1
}

auto TowerQuest::log_goes_to(const QuestBits& quest_bits) -> bool {
    return !quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 13) || quest::bit(quest_bits, kQuest, 14);
}

auto TowerQuest::said(QuestBits& quest_bits, int npc, int string, int player) -> bool {
    if (string == kTome) {                         // no NPC check
        bool changed = false;
        if (tome_early) {
            if (log == 0) { log = 1; changed = true; }               // FUN_00594960: log 1, flag 1
            if (log == 3) { log = 2; changed = true; if (state < 3) quest::state_to(state, 3); }   // log 2, flag 1
            news = news || changed;
        }
        if (state < 2) { quest::state_to(state, 2); mark(quest_bits); }
        else if (changed) mark(quest_bits);
        return false;
    }
    const bool town = npc == monster_ids::kCharsi || npc == monster_ids::kKashya || npc == monster_ids::kCampCain || npc == monster_ids::kWarriv
                   || npc == monster_ids::kAkara || npc == monster_ids::kGheed;
    if (!town || string < 140 || string > 145) return false;
    bool chain = false;
    if (quest::bit(quest_bits, kQuest, 13) && first_talk) { first_talk = false; quest::state_to(state, 5); chain = true; }
    if (due.has(player)) { due.remove(player); told.add(player); }
    return chain;
}

}  // namespace d2d::rules
