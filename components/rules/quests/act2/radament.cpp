// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of radament.hpp's functions; their notes are in the header.
#include "radament.hpp"

#include <level_ids.hpp>
#include <quest.hpp>
#include <quest_clock.hpp>

#include <vector>

namespace d2d::rules {

const std::vector<RadamentQuest::E> RadamentQuest::kBlocks[5] = {
    { { kAtma, 304, true } },
    { { kAtma, 310, false }, { 175, 307, false }, { 198, 305, false }, { 199, 306, false }, { 177, 312, false }, { 202, 313, false },
      { 244, 314, false }, { 210, 311, false }, { 200, 308, false }, { 178, 309, false } },
    { { kAtma, 317, false }, { 175, 315, false }, { 198, 318, false }, { 199, 320, false }, { 177, 322, false }, { 202, 321, false },
      { 244, 324, false }, { 210, 316, false }, { 200, 319, false }, { 178, 323, false } },
    { { kAtma, 334, true }, { 198, 325, false }, { 199, 330, false }, { 177, 326, false }, { 202, 327, false }, { 244, 333, false },
      { 210, 328, false }, { 200, 329, false }, { 178, 332, false } },
    { { 175, 331, false }, { kAtma, 334, false }, { 198, 325, false }, { 199, 330, false }, { 177, 326, false }, { 244, 333, false },
      { 210, 328, false }, { 200, 329, false }, { 178, 332, false } },
};

// The player joins (FUN_00599230). Done with the book due but gone: the
// quest's bits go, to be done again in a later game.
auto RadamentQuest::join(QuestBits& quest_bits, QuestBits& game_bits, bool has_book) -> void {
    if (quest::bit(quest_bits, kQuest, 0)) {
        if (quest::bit(quest_bits, kQuest, 5) && !has_book)
            for (const int bit : { 0, 1, 15, 5 }) quest::set(quest_bits, kQuest, bit, false);
        quest::set(game_bits, kQuest, 13);
        open = false; state = 0;
        return;
    }
    if (quest::bit(quest_bits, kQuest, 15)) { reward_closed = quest::bit(quest_bits, kQuest, 1); state = 0; open = false; return; }
    if (quest::bit(quest_bits, kQuest, 4)) { log = 2; state = 3; }
    else if (quest::bit(quest_bits, kQuest, 3)) { state = 3; log = 1; }
    else if (quest::bit(quest_bits, kQuest, 2)) { state = 2; log = 1; }
}

auto RadamentQuest::talk(const QuestBits& quest_bits, int npc, int player) const -> std::vector<QuestMsg> {
    int block = -1;
    if (quest::bit(quest_bits, kQuest, 1)) block = 3;
    else if (rewarded.has(player)) block = 4;
    else if (!quest::bit(quest_bits, kQuest, 0) && state != 0 && (state < 4 || quest::bit(quest_bits, kQuest, 13))) block = state - 1;
    std::vector<QuestMsg> out;
    if (block >= 0 && block <= 4)
        for (const auto& entry : kBlocks[block]) if (entry.npc == npc) out.push_back({ entry.string, entry.greet });
    return out;
}

// Atma's "!" (FUN_00598910).
auto RadamentQuest::alert(const QuestBits& quest_bits, int npc) const -> bool {
    if (npc != kAtma || quest::bit(quest_bits, kQuest, 0)) return false;
    return (open && state == 1 && !quest::bit(quest_bits, kQuest, 15)) || quest::bit(quest_bits, kQuest, 1);
}

// The player heard `string` from `npc` (FUN_00598a70). Atma's thanks with
// the reward due: done (the book was the reward).
auto RadamentQuest::said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string, int player) -> void {
    if (npc != kAtma) return;
    if (string == kInit) { pending = true; quest::state_to(state, 2); mark(quest_bits); return; }
    if (string != kSuccess || !quest::bit(quest_bits, kQuest, 1)) return;
    if (quest::bit(quest_bits, kQuest, 13)) {
        if (state != 5) { log = 0xd; pending = false; quest::state_to(state, 5); news = true; }   // flag 1 (0x598b42)
        if (!open) quest::set(game_bits, kQuest, 13);
    }
    quest::set(quest_bits, kQuest, 0);
    quest::set(quest_bits, kQuest, 1, false);
    rewarded.add(player);
}

// The talk with `npc` closed (LAB_00598990): Atma's after her 304, log 1 (flag 1, 0x5989bc).
auto RadamentQuest::talk_closed(QuestBits& quest_bits, int npc) -> void {
    if (npc != kAtma || !pending) return;
    log = 1; pending = false; news = true;
    mark(quest_bits);
}

// The player went from level `from` (LAB_00599130): out of town.
auto RadamentQuest::enter(QuestBits& quest_bits, int from, int player) -> void {
    if (from != level_ids::kLutGholein) return;
    rewarded.remove(player);                         // FUN_00545310
    if (state == 2 && !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1)) { quest::state_to(state, 3); mark(quest_bits); }
}

// Radament's GreaterMummy think (FUN_005f2b10 at 0x5f2c47 -> FUN_00599420):
// in Sewers Level 3 (0x31), while open and state < 3 or log < 2, clears the
// pending talk-closed callback (+0xa8 = 0), raises state to 3, sets log 2
// (news flag 1 the first time via data+9, then 0), and requests 0x5989e0
// (`mark`) whenever log moved to 2 or state moved to 3.
auto RadamentQuest::engaged(int level_id) -> bool {
    if (!open || (state >= 3 && log >= 2) || level_id != kLair) return false;
    pending = false;
    bool changed = false;
    if (state < 3) { quest::state_to(state, 3); changed = true; }
    if (log < 2) {
        log = 2;
        if (!notified) { notified = true; news = true; }
        return true;
    }
    return changed;
}

auto RadamentQuest::killed(QuestBits& quest_bits, QuestBits& game_bits, bool nearby, bool has_book) -> Kill {
    if (!open) return {};
    quest::state_to(state, 4);
    quest::set(game_bits, kQuest, 13);
    pending = false;                          // +0xa8 = 0
    const bool first = !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1);
    if (first && nearby) for (const int bit : { 13, 1, 5 }) quest::set(quest_bits, kQuest, bit);
    else if (first) quest::set(quest_bits, kQuest, 14);   // LAB_00598dc0
    if (log_in == 0) log_in = quest_timer_steps(0xc);
    return { quest::bit(quest_bits, kQuest, 5) && !has_book ? 1 : 0, quest::bit(quest_bits, kQuest, 13) };
}

// The Book of Skill read (0x55cd31 / 0x55e3d0): only while bit 5 is set;
// it clears, and a skill point (stat 5).
auto RadamentQuest::read_book(QuestBits& quest_bits) -> bool {
    if (!quest::bit(quest_bits, kQuest, 5)) return false;
    quest::set(quest_bits, kQuest, 5, false);
    return true;
}

void RadamentQuest::mark(QuestBits& quest_bits) const {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return;
    if (state == 2) quest::set(quest_bits, kQuest, 2);
    if (state == 3) quest::set(quest_bits, kQuest, log == 1 ? 3 : 4);
}

void RadamentQuest::tick() {
    if (log_in > 0 && --log_in == 0 && state == 4) { log = 3; news = true; }
}

}  // namespace d2d::rules
