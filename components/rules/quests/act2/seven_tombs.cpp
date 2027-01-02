// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of seven_tombs.hpp's functions; their notes are in the header.
#include "seven_tombs.hpp"

#include <level_ids.hpp>
#include <quest.hpp>
#include <quest_clock.hpp>

#include <array>
#include <utility>
#include <vector>

namespace d2d::rules {

const std::vector<SevenTombsQuest::E> SevenTombsQuest::kBlocks[7] = {
    { { kJerhyn, 430, true } },
    { { 176, 434, false }, { 175, 433, false }, { 198, 441, false }, { 199, 432, false }, { kJerhyn, 431, false }, { 177, 439, false },
      { 202, 438, false }, { 244, 440, false }, { kMeshif, 436, false }, { 200, 435, false }, { 178, 437, false } },
    { { kTyrael, 302, true } },
    { { 176, 445, false }, { 175, 446, false }, { 198, 451, false }, { 199, 443, false }, { 177, 449, false }, { kJerhyn, 442, true },
      { kTyrael, 302, true }, { 202, 444, false }, { 244, 452, false }, { kMeshif, 450, false }, { 200, 448, false }, { 178, 447, false } },
    { { 176, 445, false }, { 175, 446, false }, { 198, 451, false }, { 199, 443, false }, { 177, 449, false }, { kJerhyn, 442, false },
      { kTyrael, 302, true }, { 202, 444, false }, { 244, 452, false }, { 200, 448, false }, { 178, 447, false } },
    { { kMeshif, 450, true } },
    { { 176, 445, true }, { 175, 446, true }, { 177, 449, true }, { 202, 444, true }, { 244, 452, true }, { 178, 447, true } },
};

auto SevenTombsQuest::join(QuestBits& quest_bits) -> void {           // LAB_0059d4f0
    quest::set(quest_bits, 10, 9, false);
    if (quest::bit(quest_bits, 10, 0)) { later = true; staff_placed = true; }
    // Done: data +0x3d (0x59d5a4). He is still there, and goes at his first think (World::tyrael_frame).
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 15)) { open = false; tyrael_done = true; return; }
    if (quest::bit(quest_bits, kQuest, 2)) { log = 1; state = 2; }
    else if (quest::bit(quest_bits, kQuest, 3)) { log = 5; state = 5; }
    else if (quest::bit(quest_bits, kQuest, 4)) { log = 6; state = 5; }
}

// The log (+0xe8, FUN_0059ca50).
auto SevenTombsQuest::log_state(const QuestBits& quest_bits) const -> int {
    if (!quest::bit(quest_bits, 7, 0) || quest::bit(quest_bits, kQuest, 0)) return 0;
    if (quest::bit(quest_bits, kQuest, 3)) return 5;
    if (quest::bit(quest_bits, kQuest, 4)) return 6;
    if (!open) return 0;
    if (quest::bit(quest_bits, kQuest, 5) || state < 3) return log;
    return 0xc;
}

// The player went from `from` to `dest` (FUN_0059d1c0): levels 40..74. The Canyon's log 1 is flag 1
// (0x59d299); the true tomb's and the Lair's log 2 flag 0 (0x59d2e1).
auto SevenTombsQuest::enter(QuestBits& quest_bits, int from, int dest, int player) -> void {
    if (dest < level_ids::kLutGholein || dest > level_ids::kArcaneSanctuary) return;
    if (from == level_ids::kLutGholein) rewarded.remove(player);
    if (!open) return;
    if (!duriel_dead && true_tomb) {
        if (dest == true_tomb) {
            if (state == 2) return;
            quest::state_to(state, 2);
            if (log <= 1) log = 2;
            mark(quest_bits);
            return;
        }
        if (dest == kCanyon) {
            if (state == 0) { quest::state_to(state, 2); mark(quest_bits); }
            if (log == 0) { log = 1; news = true; }
            return;
        }
    }
    if (dest != kLair || state > 1) return;
    quest::state_to(state, 2);
    if (log <= 1) log = 2;
    mark(quest_bits);
}

// `arcane_done`: the game's quest 12 bit 13 (0x59c61e), the journal's portal open: Drognan stays quiet in block 1.
auto SevenTombsQuest::talk(const QuestBits& quest_bits, int npc, bool arcane_done, int player) const -> std::vector<QuestMsg> {
    auto lines = [&](int block) {
        std::vector<QuestMsg> out;
        for (const auto& entry : kBlocks[block]) if (entry.npc == npc) out.push_back({ entry.string, entry.greet });
        return out;
    };
    if (npc == kTyrael) return tyrael_talks ? lines(2) : std::vector<QuestMsg>{};
    if (quest::bit(quest_bits, kQuest, 13))
        for (const auto& [who, bit] : kTownLines) if (who == npc && !quest::bit(quest_bits, kQuest, bit)) return lines(6);
    if (quest::bit(quest_bits, kQuest, 3)) return lines(3);
    if (quest::bit(quest_bits, kQuest, 4)) return npc == kMeshif ? lines(5) : lines(4);
    if (rewarded.has(player)) return lines(4);
    if (state == 0) return {};
    const bool b13 = quest::bit(quest_bits, kQuest, 13);
    if ((quest::bit(quest_bits, kQuest, 0) && !b13) || (state > 3 && !b13)) return {};
    const int block = state - 1;
    if (block == 1 && npc == 177 && arcane_done) return {};
    if (block < 0 || block > 4) return {};
    return lines(block);
}

// FUN_0059d300.
auto SevenTombsQuest::alert(const QuestBits& quest_bits, int npc) const -> bool {
    if (npc == kJerhyn) {
        if (quest::bit(quest_bits, kQuest, 0)) return false;
        return (state == 1 && !quest::bit(quest_bits, kQuest, 3) && !quest::bit(quest_bits, kQuest, 4)) || quest::bit(quest_bits, kQuest, 3);
    }
    if (npc == kMeshif) return quest::bit(quest_bits, kQuest, 4);
    if (npc == kTyrael) return open && duriel_dead && !tyrael_portal;
    if (!quest::bit(quest_bits, kQuest, 13)) return false;
    for (const auto& [who, bit] : kTownLines) if (who == npc) return !quest::bit(quest_bits, kQuest, bit);
    return false;
}

auto SevenTombsQuest::said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string, bool in_lair, int player) -> Heard {
    Heard out;
    if (npc == kTyrael) {
        if (!open || string != kTyraelLine || tyrael_portal) return out;
        out.town_portal = true;
        quest::state_to(state, 4);
        // FUN_0059c860, in the Lair (0x49) -> FUN_0059c810: bits 13 and 3, Act 3 opened (FUN_00538680 EDX 2).
        if (!quest::bit(quest_bits, kQuest, 13) && !quest::bit(quest_bits, kQuest, 3) && !quest::bit(quest_bits, kQuest, 4) && in_lair) {
            quest::set(quest_bits, kQuest, 13);
            quest::set(quest_bits, kQuest, 3);
            out.act3 = true;
        }
        tyrael_portal = true;
        tyrael_pending = true;
        return out;
    }
    if (npc == kJerhyn && string == kStart) { quest::state_to(state, 2); jerhyn_pending = true; return out; }
    if (npc == kJerhyn && string == kReward) {
        if (!quest::bit(quest_bits, kQuest, 3)) return out;
        if (quest::bit(quest_bits, kQuest, 13)) quest::state_to(state, 5);
        reward_pending = true;
        quest::set(quest_bits, kQuest, 4);
        quest::set(quest_bits, kQuest, 3, false);
        return out;
    }
    if (npc == kMeshif && string == kMeshifLine) {
        if (!quest::bit(quest_bits, kQuest, 4)) return out;
        out.take_staff = quest::bit(quest_bits, 10, 0);
        if (quest::bit(quest_bits, kQuest, 13)) { quest::set(game_bits, kQuest, 13); quest::state_to(state, 5); log = 0xd; news = true; }   // flag 1 (0x59cdfc)
        quest::set(quest_bits, kQuest, 0);
        quest::set(quest_bits, kQuest, 4, false);
        rewarded.add(player);
        return out;
    }
    static constexpr std::array<std::pair<int, int>, 6> kLineBits{ { { 444, 9 }, { 445, 6 }, { 446, 7 }, { 447, 11 }, { 449, 8 }, { 452, 10 } } };
    for (const auto& [line, bit] : kLineBits) if (string == line) quest::set(quest_bits, kQuest, bit);
    return out;
}

// The talk with `npc` closed (LAB_0059c760): Tyrael's log 4 (0x59c798), Jerhyn's log 1 after 430 (0x59c7c4) or
// 6 after 442 (0x59c7e2), each flag 1.
auto SevenTombsQuest::talk_closed(QuestBits& quest_bits, int npc) -> bool {
    if (npc == kTyrael) { if (tyrael_pending) { log = 4; tyrael_pending = false; news = true; } return false; }
    if (npc != kJerhyn) return false;
    if (jerhyn_pending) { log = 1; jerhyn_pending = false; }
    else if (reward_pending) { log = 6; reward_pending = false; }
    else return false;
    news = true;
    mark(quest_bits);
    return true;                                         // 0x59c7fb
}

// Duriel died (FUN_0059d050). `by_him`: the player at his death without
// bit 0 / 3 / 4 / 5 gets bit 5 (FUN_0059cfb0: in the Lair).
auto SevenTombsQuest::duriel_died(QuestBits& quest_bits, bool by_him) -> void {
    if (open) { quest::state_to(state, 3); if (log_in == 0) log_in = quest_timer_steps(8); }
    if (by_him && !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 3) && !quest::bit(quest_bits, kQuest, 4)) quest::set(quest_bits, kQuest, 5);
    duriel_dead = true;
    tyrael_talks = true;
}

// The staff into the orifice (FUN_0059dd80). The Horadric Staff done
// (quest 10 bits 0, 13; the staff and its parts taken), the timer to the
// way down (FUN_0059d870) once, of `ticks` (staff_ticks).
auto SevenTombsQuest::staff_in(QuestBits& quest_bits, int ticks) -> void {
    quest::set(quest_bits, 10, 0);
    quest::set(quest_bits, 10, 13);
    staff_placed = true;
    if (!timer_started) { timer_started = true; open_in = ticks; }
}

// The orifice's room comes up (InitFn 21, FUN_0059db50). True: it's
// open (mode 2): the staff went in, in this game or an earlier one.
auto SevenTombsQuest::orifice_seen() -> bool {
    if (later && !timer_started && !lair_open) { timer_started = true; open_in = 1; return true; }
    return lair_open;
}

// A quest-clock step. True: the way down opens (object 100 by the orifice). Duriel's timer's log 3 is flag 1 (0x59cf07).
auto SevenTombsQuest::tick() -> bool {
    if (log_in > 0 && --log_in == 0 && log != 3 && log != 4 && log != 5) { log = 3; news = true; }
    if (open_in < 0 || open_in-- > 0) return false;
    timer_started = false;
    if (!staff_placed) return false;
    staff_placed = false;
    lair_open = true;
    return true;
}

}  // namespace d2d::rules
