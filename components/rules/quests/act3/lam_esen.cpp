// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of lam_esen.hpp's functions; their notes are in the header.
#include "lam_esen.hpp"

#include <quest.hpp>

#include <vector>

namespace d2d::rules {

const std::vector<LamEsenQuest::E> LamEsenQuest::kBlocks[5] = {
    { { 254, 549, true } },
    { { 254, 550, false }, { 255, 551, false }, { 264, 552, false }, { 252, 553, false }, { 253, 554, false }, { 245, 555, false }, { 297, 556, false } },
    { { 254, 557, false }, { 255, 558, false }, { 264, 559, false }, { 252, 560, false }, { 253, 561, false }, { 245, 562, false }, { 297, 563, false } },
    { { 254, 564, true }, { 255, 565, false }, { 264, 566, false }, { 252, 567, false }, { 253, 568, false }, { 245, 569, false }, { 297, 570, false } },
    { { 245, 569, false }, { 297, 570, false } },
};

void LamEsenQuest::join(QuestBits& quest_bits, QuestBits& game_bits, bool has_tome, int player) {
    if (quest::bit(quest_bits, kQuest, 0)) { quest::set(game_bits, kQuest, 13); return; }
    if (has_tome) {
        state = 4; log = 2; ++holders; stand_taken = true; held = true;
        if (player >= 0) holders_list.add(player);   // 0x5b7c8c..0x5b7c95
        return;
    }
    if (quest::bit(quest_bits, kQuest, 3)) { state = 3; log = 1; }
    else if (quest::bit(quest_bits, kQuest, 2)) { state = 2; log = 1; }
}

auto LamEsenQuest::enter(QuestBits& quest_bits, int from, int into, int player) -> bool {
    if (into == kLowerKurast && open && state == 0) state = 1;
    if (from != kDocks) return false;
    if (player >= 0) rewarded.remove(player);   // 0x5b7648 -> FUN_00545310
    if (state != 2 || quest::bit(quest_bits, kQuest, 0)) return false;
    if (log != 1) { log = 1; news = true; }
    quest::state_to(state, 3);
    told(quest_bits);
    return true;
}

void LamEsenQuest::told(QuestBits& quest_bits) const {
    if (!quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1) && (state == 2 || state == 3)) quest::set(quest_bits, kQuest, 2);
}

auto LamEsenQuest::take(const QuestBits& quest_bits) -> bool {
    if (!open || stand_taken || quest::bit(quest_bits, kQuest, 0)) return false;
    stand_taken = held = true;
    ++holders;
    if (state != 3) quest::state_to(state, 3);
    if (log != 1) log = 1;
    return true;
}

auto LamEsenQuest::talk(const QuestBits& quest_bits, int npc, bool has_tome, int player) const -> std::vector<QuestMsg> {
    const bool done = quest::bit(quest_bits, kQuest, 0);
    if (done && !quest::bit(quest_bits, kQuest, 13)) return {};
    int block = -1;
    if (has_tome) block = 3;
    else if (done) block = rewarded.has(player) ? 4 : -1;
    else if (open && state >= 1 && state <= 3) block = state - 1;
    std::vector<QuestMsg> out;
    if (block >= 0)
        for (const auto& entry : kBlocks[block]) if (entry.npc == npc) out.push_back({ entry.string, entry.greet });
    return out;
}

auto LamEsenQuest::alert(const QuestBits& quest_bits, int npc, bool has_tome) const -> bool {
    if (npc != kAlkor) return false;
    return (state == 1 && !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 15)) || has_tome;
}

auto LamEsenQuest::talk_closed(int npc, int player, int player_class) -> bool {
    if (npc != kAlkor || !flourish || player != flourish_player) return false;
    flourish = false;
    return player_class != 5 && player_class != 6;
}

auto LamEsenQuest::said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string, bool has_tome, bool in_act3, int player) -> Heard {
    if (npc != kAlkor || quest::bit(quest_bits, kQuest, 0)) return {};
    if (string == kInit) { quest::state_to(state, 2); log = 1; news = true; told(quest_bits); return { .told_all = true }; }
    if (string != kSuccess) return {};
    Heard out;
    log = 0xd;
    if (has_tome) { out.takes_tome = true; flourish = true; flourish_player = player; if (holders > 0) --holders; }
    if (first) {
        first = false;
        out.first = true;
        out.stat_points = hand_in_credit(quest_bits, in_act3);
    }
    rewarded.add(player);   // 0x5b78cc..0x5b78e0: unconditional, not gated on has_tome
    if (quest::bit(quest_bits, kQuest, 13) && open) {
        quest::set(game_bits, kQuest, 13);
        if (state != 5) { quest::state_to(state, 5); out.chain = true; }   // 0x5b7907..0x5b795a
    }
    return out;
}

auto LamEsenQuest::hand_in_credit(QuestBits& quest_bits, bool in_act3) -> int {
    if (in_act3 && !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1)) for (const int bit : { 13, 0, 1 }) quest::set(quest_bits, kQuest, bit);
    int points = 0;
    if (quest::bit(quest_bits, kQuest, 1)) { points = kStatPoints; quest::set(quest_bits, kQuest, 1, false); }
    if (!quest::bit(quest_bits, kQuest, 0)) quest::set(quest_bits, kQuest, 14);
    return points;
}

auto LamEsenQuest::log_state(const QuestBits& quest_bits, bool has_tome, bool single_player, bool in_act3, bool party_has_tome) const -> int {
    if (!quest::bit(quest_bits, 0xf, 0)) return 0;
    if (quest::bit(quest_bits, kQuest, 0)) return quest::bit(quest_bits, kQuest, 13) ? 0xd : 0xb;
    if (has_tome || party_has_tome) return 2;
    if (!open) return 0;
    if (state < 4) return held && holders == 0 ? (single_player ? 8 : 9) : 1;
    return in_act3 && holders != 0 ? 1 : 0xc;
}

}  // namespace d2d::rules
