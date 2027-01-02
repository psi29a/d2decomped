// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of andariel.hpp's functions; their notes are in the header.
#include "andariel.hpp"

#include <level_ids.hpp>
#include <quest.hpp>
#include <quest_clock.hpp>

#include <vector>

namespace d2d::rules {

const std::vector<AndyQuest::E> AndyQuest::kBlocks[5] = {
    { { kCain, 166, true } },
    { { kAkara, 168, false }, { kKashya, 172, false }, { 154, 169, false }, { kCain, 167, false }, { 147, 170, false }, { kWarriv, 171, false } },
    { { kKashya, 178, false }, { kWarriv, 177, false }, { 147, 175, false }, { kCain, 173, false }, { 154, 176, false }, { kAkara, 174, false } },
    { { kKashya, 181, true }, { kCain, 184, true }, { 154, 180, false }, { 147, 182, false }, { kWarriv, 183, true }, { kAkara, 179, true } },
    { { kKashya, 181, false }, { kCain, 184, false }, { 154, 180, false }, { 147, 182, false }, { kWarriv, 183, false }, { kAkara, 179, false } },
};

// The player joins (0x596900).
auto AndyQuest::join(const QuestBits& quest_bits) -> void {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 15)) { active = false; return; }
    if (quest::bit(quest_bits, kQuest, 4)) { log = 2; state = 3; }
    else if (quest::bit(quest_bits, kQuest, 3)) { state = 3; log = 1; }
    else if (quest::bit(quest_bits, kQuest, 2)) { state = 2; log = 1; }
}

// A quest-clock step (QuestClock). 1: the kill's town portal is due at
// the player, if they're in Andariel's lair (her timer's 10, FUN_00596490).
// Her death hook sets +0x192 whoever killed her, but starts the timer
// (LAB_00596500) only with +9 (0x59678f skips FUN_00543f10): a game whose
// first join had the quest done or closed opens no portal.
auto AndyQuest::tick() -> int {
    if (start_in > 0 && --start_in == 0 && state == 0) quest::state_to(state, 1);
    if (after_kill == 0 || !active) { after_kill_steps = 0; return 0; }
    if (++after_kill_steps < quest_timer_steps(1)) return 0;
    after_kill_steps = 0;
    ++after_kill;
    if (after_kill == 12) {
        if (log != 3 && log != 0xd) { log = 3; news = true; }   // flag 1 (0x59656a)
        after_kill = 0;
    }
    return after_kill == 10;
}

auto AndyQuest::talk(const QuestBits& quest_bits, int npc, int player) const -> std::vector<QuestMsg> {
    const bool bit0 = quest::bit(quest_bits, kQuest, 0), b13 = quest::bit(quest_bits, kQuest, 13);
    const bool listed = (npc == kCain && cain.has(player)) || (npc == kAkara && akara.has(player)) || (npc == kKashya && kashya.has(player));
    const bool cak = npc == kCain || npc == kAkara || npc == kKashya;
    int block = -1;
    if (listed) block = 3;
    else if (quest::bit(quest_bits, kQuest, 1)) block = cak ? 4 : 3;
    else if (rewarded.has(player)) block = 4;
    else if (state == 1 && npc == kCain && !bit0) block = 0;
    else if (state != 0 && !(bit0 && !b13) && !(state >= 4 && !b13) && !(bit0 && b13)) block = state - 1;
    std::vector<QuestMsg> out;
    if (block >= 0 && block <= 4)
        for (const auto& entry : kBlocks[block]) if (entry.npc == npc) out.push_back({ entry.string, entry.greet });
    return out;
}

// The balloon over `npc` (FUN_005967f0).
auto AndyQuest::alert(const QuestBits& quest_bits, int npc, int player) const -> bool {
    const bool bit0 = quest::bit(quest_bits, kQuest, 0), bit1 = quest::bit(quest_bits, kQuest, 1);
    if (npc == kCain) return cain.has(player) || (!bit0 && state == 1 && !bit1);
    if (npc == kWarriv) return !bit0 && bit1;
    return (npc == kAkara && akara.has(player)) || (npc == kKashya && kashya.has(player));
}

// The player heard `string` from `npc` (FUN_00595c60). True: Warriv's
// reward — done (bit 0), and the quest's complete message.
auto AndyQuest::said(QuestBits& quest_bits, int npc, int string, int player) -> bool {
    if (npc == kCain && string == 166) { quest::state_to(state, 2); cain_pending = true; mark(quest_bits); }
    if (npc == kCain && string == 184) cain.remove(player);
    if (npc == kAkara && string == 179) akara.remove(player);
    if (npc == kKashya && string == 181) kashya.remove(player);
    if (npc != kWarriv || string != 183 || !quest::bit(quest_bits, kQuest, 1)) return false;
    if (quest::bit(quest_bits, kQuest, 13)) { log = 0xd; quest::state_to(state, 5); }
    quest::set(quest_bits, kQuest, 1, false);
    quest::set(quest_bits, kQuest, 0);
    rewarded.add(player);
    return true;
}

// The talk with `npc` closed (0x595b80).
auto AndyQuest::talk_closed(int npc) -> void {
    if (npc == kCain && cain_pending) { log = 1; cain_pending = false; news = true; }   // flag 1 (0x595baf)
}

// The player went from level `from` to `dest` (FUN_00596010). Into
// Catacombs 4 (0x25) under log 2: log 2 (0x596058, flag 1); into another
// Catacombs level (0x22..0x24) with log 0: log 1 (0x596087, flag 0). The
// Catacombs count only with the record open (+9); out of town to anywhere
// else takes the player off rec+0x1c (FUN_00545310). The
// marks (LAB_00595bd0) run over every player, and only when the state or the
// log moved.
auto AndyQuest::enter(QuestBits& quest_bits, int from, int dest, int player) -> bool {
    if (!active || dest < 34 || dest > 37) {
        if (state == 4 && dest == level_ids::kLutGholein) { quest::state_to(state, 5); return false; }
        if (from != 1) return false;
        rewarded.remove(player);
        if (state != 2 || quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return false;
        quest::state_to(state, 3);
        mark(quest_bits);
        return true;
    }
    bool moved = state <= 2;
    if (moved) quest::state_to(state, 3);
    if (dest == level_ids::kCatacombsLevel4) {
        if (log < 2) { log = 2; news = true; moved = true; }
    } else if (log == 0) {
        log = 1;
        moved = true;
    }
    if (moved) mark(quest_bits);
    return moved;
}

// Andariel died (FUN_005965a0). True: the player's kill for the quest
// (bits 13 and 1, FUN_00596210) — Act 2 opens and her quest drop is
// due: two chipped gems, one standard. A merc's or pet's kill is its
// owner's (Fight::Kill::killer).
auto AndyQuest::killed(QuestBits& quest_bits) -> bool {
    const bool first = !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1);
    if (first) { quest::set(quest_bits, kQuest, 13); quest::set(quest_bits, kQuest, 1); }
    after_kill = 1;
    quest::state_to(state, 4);
    return first;
}

// A player in her level at her death (FUN_00596260): Cain, Akara and
// Kashya have news for them, unless they're done or closed.
auto AndyQuest::in_lair(const QuestBits& quest_bits, int player) -> void {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 15)) return;
    cain.add(player); akara.add(player); kashya.add(player);
}

void AndyQuest::mark(QuestBits& quest_bits) const {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return;
    if (state == 2) quest::set(quest_bits, kQuest, 2);
    if (state == 3) quest::set(quest_bits, kQuest, log == 1 ? 3 : 4);
}

}  // namespace d2d::rules
