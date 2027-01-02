// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of tools.hpp's functions; their notes are in the header.
#include "tools.hpp"

#include <quest.hpp>

#include <vector>

namespace d2d::rules {

const std::vector<ToolsQuest::E> ToolsQuest::kBlocks[5] = {
    { { kCharsi, 146, true } },
    { { 148, 148, false }, { 150, 149, false }, { 265, 147, false }, { kCharsi, 150, false }, { 147, 151, false }, { 155, 153, false } },
    { { 150, 156, false }, { 155, 159, false }, { kCharsi, 157, false }, { 265, 154, false }, { 148, 155, false }, { 147, 158, false } },
    { { 150, 162, false }, { 155, 165, false }, { kCharsi, 163, true }, { 265, 160, false }, { 148, 161, false }, { 147, 164, false } },
    { { 150, 162, false }, { 155, 165, false }, { 265, 160, false }, { 148, 161, false }, { 147, 164, false } },
};

// A later player joins (+0xd8, LAB_005919d0): holding the malus, with
// +9 and not returned, a carrier more; the first, the stand used: log 2.
auto ToolsQuest::join_more(bool holding) -> void {
    if (holding && active && state != 5 && ++carriers == 1 && dropped) log = 2;
}

// The chain reached it (+0xf0, FUN_00591e40): open (Charsi's "!").
// True: it passes on to the next (+0x10 = 6).
auto ToolsQuest::open() -> bool {
    if (state == 0 && active) { quest::state_to(state, 1); return false; }
    return state == 5 || !active;
}

auto ToolsQuest::talk(const QuestBits& quest_bits, int npc, bool holding, int clvl) const -> std::vector<QuestMsg> {
    const bool bit0 = quest::bit(quest_bits, kQuest, 0);
    if (bit0 && !quest::bit(quest_bits, kQuest, 13)) return {};
    int block = -1;
    if (holding) { if (clvl >= kClvl && !bit0) block = 3; }
    else if (!bit0 && state != 0 && state != 4) block = state - 1;
    std::vector<QuestMsg> out;
    if (block >= 0 && block <= 4)
        for (const auto& entry : kBlocks[block]) if (entry.npc == npc) out.push_back({ entry.string, entry.greet });
    return out;
}

// The balloon over `npc` (FUN_00591c30): Charsi, while it's open or
// the malus comes back at clvl 8+.
auto ToolsQuest::alert(const QuestBits& quest_bits, int npc, bool holding, int clvl) const -> bool {
    if (npc != kCharsi || quest::bit(quest_bits, kQuest, 0)) return false;
    if (state == 1 && !quest::bit(quest_bits, kQuest, 1)) return true;
    return clvl >= kClvl && holding;
}

// The player heard `string` from `npc` (FUN_00591490). True: Charsi
// took the malus back (the caller removes it, FUN_00544160) — the
// imbue's due (bits 13 and 1) and "quest complete" (0xca7). The state
// going 4 → 5 runs the chain (+0xf0); else, the malus carried into the
// game, quest 6's (+0x10) runs directly.
auto ToolsQuest::said(QuestBits& quest_bits, int npc, int string, bool holding) -> bool {
    if (npc != kCharsi) return false;
    if (string == 146) { quest::state_to(state, 2); given = true; return false; }
    if (string != 163 || quest::bit(quest_bits, kQuest, 0) || !holding) return false;
    quest::set(quest_bits, kQuest, 13);
    quest::set(quest_bits, kQuest, 1);
    if (active && state == 4) { quest::state_to(state, 5); returned = true; game_returned = true; }
    return true;
}

// Another party member's share when the malus comes back (FUN_00540510,
// 0x591430): clvl 8+, neither done nor due: bits 13 and 1.
auto ToolsQuest::party_credit(QuestBits& quest_bits, int clvl) -> void {
    if (clvl < kClvl || quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return;
    quest::set(quest_bits, kQuest, 13);
    quest::set(quest_bits, kQuest, 1);
}

// The talk with `npc` closed (0x5913c0).
auto ToolsQuest::talk_closed(QuestBits& quest_bits, int npc) -> void {
    if (npc != kCharsi) return;
    if (given) { mark(quest_bits); log = 1; given = false; news = true; }   // flag 1 (0x5913ff)
    else if (returned) { log = 0xd; returned = false; news = true; }        // flag 1 (0x591421)
}

// The player left level `from` (+0xac, LAB_00591810): out of town after Charsi gave it. The marks (0x591340) run over every player.
auto ToolsQuest::enter(QuestBits& quest_bits, int from) -> bool {
    if (!active || from != 1 || state != 2 || quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return false;
    if (log != 1) news = true;                            // flag 1 (0x591891), only for a change
    log = 1;
    quest::state_to(state, 3);
    mark(quest_bits);
    return true;
}

auto ToolsQuest::operate(QuestBits& quest_bits, int clvl) -> Stand {
    if (!active) return Stand::refuse;
    if (dropped || quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return Stand::none;
    if (clvl < kClvl) return Stand::refuse;
    dropped = true;
    if (state != 4) { quest::state_to(state, 4); mark(quest_bits); }
    log = 1;
    return Stand::drop;
}

// The malus went into the inventory (FUN_00591960). True: the first
// time — bit 6, and the player's line (FUN_00553380).
auto ToolsQuest::picked_up(QuestBits& quest_bits) -> bool {
    log = 2; news = true;                                // flag 1 (0x5919b4)
    if (quest::bit(quest_bits, kQuest, 6)) return false;
    quest::set(quest_bits, kQuest, 6);
    return true;
}

// Charsi imbued an item (FUN_00591790): done, the reward's used.
auto ToolsQuest::imbued(QuestBits& quest_bits) -> void {
    quest::set(quest_bits, kQuest, 0);
    quest::set(quest_bits, kQuest, 1, false);
}

// The quest log's state (FUN_00591d30).
auto ToolsQuest::log_state(const QuestBits& quest_bits, bool holding, int clvl) const -> int {
    if (quest::bit(quest_bits, kQuest, 1)) return 10;
    if (holding) return quest::bit(quest_bits, kQuest, 0) ? 0 : 2;
    if (!active) return 0;
    if (quest::bit(quest_bits, kQuest, 13)) return 0xd;
    if (quest::bit(quest_bits, kQuest, 14)) return 0xc;
    if (state < 5) return log;
    return game_returned ? (clvl >= kClvl ? 12 : 4) : 0;
}

void ToolsQuest::mark(QuestBits& quest_bits) const {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return;
    if (state == 2) quest::set(quest_bits, kQuest, 2);
    if (state == 3 || state == 4) quest::set(quest_bits, kQuest, 3);
}

void ToolsQuest::join(const QuestBits& quest_bits, bool holding) {
    carried_in = holding;
    carriers = holding ? 1 : 0;
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 15)) { active = false; return; }
    if (quest::bit(quest_bits, kQuest, 2)) { log = 1; state = 2; }
    else if (quest::bit(quest_bits, kQuest, 3)) { state = 3; log = 1; }
}

}  // namespace d2d::rules
