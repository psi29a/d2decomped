// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of tainted_sun.hpp's functions; their notes are in the header.
#include "tainted_sun.hpp"

#include <level_ids.hpp>
#include <quest.hpp>
#include <quest_clock.hpp>

#include <algorithm>
#include <array>
#include <vector>

namespace d2d::rules {

const std::vector<TaintedSunQuest::E> TaintedSunQuest::kBlocks[5] = {
    { { 176, 344, false }, { 175, 343, false }, { 198, 341, false }, { 199, 342, false }, { kDrognan, 348, true }, { 202, 347, false },
      { 244, 350, false }, { 210, 349, false }, { 200, 345, false }, { 201, 340, false }, { 178, 346, false } },
    { { 176, 344, false }, { 175, 343, false }, { 198, 341, false }, { 199, 342, false }, { kDrognan, 348, false }, { 202, 347, false },
      { 244, 350, false }, { 210, 349, false }, { 200, 345, false }, { 201, 340, false }, { 178, 346, false } },
    { { 176, 361, false }, { 175, 353, false }, { 198, 352, false }, { 199, 359, false }, { kDrognan, 358, false }, { 202, 357, false },
      { 244, 360, false }, { 210, 355, false }, { 201, 351, false }, { 200, 354, false }, { 178, 356, false } },
    { { 176, 368, true }, { 175, 366, true }, { 198, 363, true }, { 199, 364, true }, { kDrognan, 371, true }, { 202, 370, true },
      { 244, 372, true }, { 210, 367, true }, { 200, 365, true }, { 201, 362, true } },
    { { 176, 368, false }, { 175, 366, false }, { 198, 363, false }, { 201, 362, false }, { 199, 364, false }, { kDrognan, 371, false },
      { 202, 370, false }, { 210, 367, false }, { 200, 365, false }, { 178, 369, false } },
};

// The player joins (FUN_0059a5d0); done or closed: shut for the game.
auto TaintedSunQuest::join(const QuestBits& quest_bits, QuestBits& game_bits) -> void {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 15)) open = false;
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) { quest::set(game_bits, kQuest, 13); return; }
    if (!quest::bit(quest_bits, kQuest, 2)) return;
    darken();                                 // FUN_0059a570: their sky's dark again
    if (quest::bit(quest_bits, kQuest, 4)) { log = 2; state = 3; }
    else if (quest::bit(quest_bits, kQuest, 3)) { log = 2; state = 2; }
    else { log = 1; state = 1; }
}

// The player went from level `from` to `dest` (FUN_0059ee00). True:
// the desert's far end starts the darkness's timer, kDarkLow..kDarkHigh - 1
// ticks on the quest seed (FUN_0059edc0), which the caller rolls into dark_in.
auto TaintedSunQuest::enter(int from, int dest, int player) -> bool {
    const bool starts = (dest == kLostCity || dest == kValley) && state == 0 && open && dark_in < 0 && !dark;
    if (from == level_ids::kLutGholein) {
        rewarded.remove(player);                     // FUN_00545310
        if (state == 2) quest::state_to(state, 3);
    }
    return starts;
}

// A quest-clock step (QuestClock). The darkness's dark_in counts ticks:
// it goes on the (dark_in + 1)th step (LAB_0059ed80: log 1, flag 1 at 0x59a364); the altar's timer
// (LAB_0059a700) sends log 3 (flag 1, 0x59a71e).
auto TaintedSunQuest::tick(QuestBits& quest_bits) -> bool {
    const bool darkens = dark_in >= 0 && dark_in-- == 0 && !dark;
    if (darkens) { darken(); news = true; mark(quest_bits); }
    if (log_in > 0 && --log_in == 0 && state == 4) { log = 3; news = true; }
    return darkens;                                      // 0x59edb3
}

// The altar's room comes up (InitFn 20 -> FUN_0059a3f0): in the temple,
// dark if not yet (log 1, flag 1 at 0x59a364); log 2 if none (flag 1, 0x59a455). Its mode: 2 once used.
auto TaintedSunQuest::altar_seen() -> void {
    if (!open) return;
    if (state < 2) { darken(); state = 3; news = true; }
    if (log == 0) { log = 2; news = true; }
}

auto TaintedSunQuest::talk(const QuestBits& quest_bits, int npc, int player) const -> std::vector<QuestMsg> {
    int block = -1;
    if (quest::bit(quest_bits, kQuest, 1)) block = 3;
    else if (quest::bit(quest_bits, kQuest, 14)) return {};
    else if (rewarded.has(player)) block = 4;
    else if (state != 0 && open && !quest::bit(quest_bits, kQuest, 0) && state <= 3) block = state - 1;
    std::vector<QuestMsg> out;
    if (block >= 0)
        for (const auto& entry : kBlocks[block]) if (entry.npc == npc) out.push_back({ entry.string, entry.greet });
    return out;
}

// The "!" (FUN_0059a1c0): the reward due, over the town's people; or
// Drognan while it's new.
auto TaintedSunQuest::alert(const QuestBits& quest_bits, int npc) const -> bool {
    static constexpr std::array<int, 10> kTown{ 176, 175, 198, 199, 177, 202, 244, 210, 200, 201 };
    if (quest::bit(quest_bits, kQuest, 0)) return false;
    return (quest::bit(quest_bits, kQuest, 1) && std::ranges::find(kTown, npc) != kTown.end()) || (npc == kDrognan && state == 1);
}

// The player heard `string` from `npc` (LAB_0059ebe0): Drognan's 348
// tells it; any thanks (362..372) with the reward due is done. Both logs
// (2 at 0x59ecd4, 0xd at 0x59ec56) are flag 0: no send.
auto TaintedSunQuest::said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string, int player) -> void {
    if (string == kTold) {
        if (!open || npc != kDrognan) return;
        if (log == 1) log = 2;
        if (state == 1) { quest::state_to(state, 2); mark(quest_bits); }
        return;
    }
    if (string < kThanksFirst || string > kThanksLast) return;
    if (state != 5 && open && quest::bit(quest_bits, kQuest, 13)) { log = 0xd; quest::state_to(state, 5); }
    if (!quest::bit(quest_bits, kQuest, 1)) return;
    quest::set(quest_bits, kQuest, 0);
    quest::set(quest_bits, kQuest, 1, false);
    rewarded.add(player);
    if (!open) quest::set(game_bits, kQuest, 13);
}

// The altar used (FUN_0059a7e0): refused, or once: the operator's bits, the sun back, state 4.
auto TaintedSunQuest::use_altar(QuestBits& quest_bits, QuestBits& game_bits, bool has_amulet, bool has_staff) -> Use {
    const bool has_it = quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1);
    if (has_it && (quest::bit(quest_bits, 10, 0) || has_amulet || has_staff)) return { .refused = true };
    if (used) return {};
    used = true;
    Use out{ .used = true };
    out.amulets = wants_amulet(quest_bits, has_amulet, has_staff) ? 1 : 0;
    if (!open) return out;
    dark = false;
    quest::state_to(state, 4);
    if (!quest::bit(quest_bits, kQuest, 0)) {   // the operator's own share: a closed one too
        quest::set(quest_bits, kQuest, 1);
        quest::set(quest_bits, kQuest, 13);
        quest::set(quest_bits, kQuest, 14, false);
    }
    out.took_part = quest::bit(quest_bits, kQuest, 13);   // LAB_0059a730: voice 0x34
    quest::set(game_bits, kQuest, 13);
    log_in = quest_timer_steps(10);
    return out;
}

void TaintedSunQuest::mark(QuestBits& quest_bits) const {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return;
    if (state >= 1) quest::set(quest_bits, kQuest, 2);
    if (state == 2) quest::set(quest_bits, kQuest, 3);
    if (state == 3) quest::set(quest_bits, kQuest, 4);
}

void TaintedSunQuest::darken() {
    log = 1;
    if (state == 0) quest::state_to(state, 1);
    dark = true;
}

auto TaintedSunQuest::credit(QuestBits& quest_bits) -> bool {
    if (!quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 15)) {
        quest::set(quest_bits, kQuest, 1);
        quest::set(quest_bits, kQuest, 13);
    }
    return quest::bit(quest_bits, kQuest, 13);
}

void TaintedSunQuest::missed(QuestBits& quest_bits) {
    if (!quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1)) quest::set(quest_bits, kQuest, 14);
}

}  // namespace d2d::rules
