// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of guardian.hpp's functions; their notes are in the header.
#include "guardian.hpp"

#include <quest.hpp>

#include <array>
#include <vector>

namespace d2d::rules {

const std::vector<GuardianQuest::E> GuardianQuest::kBlocks[7] = {
    { { 255, 628, true } },
    { { 254, 629, false }, { 255, 631, false }, { 264, 633, false }, { 252, 635, false }, { 253, 637, false }, { 245, 639, false }, { 297, 641, false } },
    { { 254, 630, false }, { 255, 632, false }, { 264, 634, false }, { 253, 638, false }, { 245, 640, false }, { 297, 642, false } },
    { { 254, 643, false }, { 255, 645, false }, { 264, 647, false }, { 252, 649, false }, { 253, 651, false }, { 245, 653, false }, { 297, 655, false } },
    { { 254, 644, false }, { 255, 646, false }, { 264, 648, false }, { 252, 650, false }, { 253, 652, false }, { 245, 654, false }, { 297, 656, false } },
    { { 254, 657, true }, { 255, 658, true }, { 264, 659, true }, { 252, 660, true }, { 253, 661, true }, { 245, 662, true }, { 297, 663, true } },
    { { 254, 657, false }, { 255, 658, false }, { 264, 659, false }, { 252, 660, false }, { 253, 661, false }, { 245, 662, false }, { 297, 663, false } },
};

void GuardianQuest::mark(QuestBits& quest_bits) const {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 0xb)) return;
    if (state == 2 || state == 3) { quest::set(quest_bits, kQuest, state); return; }
    if ((state == 4 || state == 5) && log >= 2 && log <= 4) quest::set(quest_bits, kQuest, (state == 4 ? 2 : 5) + log);
}

void GuardianQuest::quest_step() {
    if (log_in == 0 || --log_in > 0) return;
    if (log != 4) { log = 4; news = true; }
}

auto GuardianQuest::told(const QuestBits& quest_bits) -> bool {
    return !(quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 15)) || quest::bit(quest_bits, kQuest, 13) || quest::bit(quest_bits, kQuest, 14);
}

void GuardianQuest::join(const QuestBits& quest_bits, QuestBits& game_bits) {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 0xb) || quest::bit(quest_bits, 0x17, 0)) { quest::set(game_bits, kQuest, 13); dead = true; return; }
    static constexpr std::array<std::array<int, 3>, 8> kByBit{ { { 9, 5, 4 }, { 8, 5, 3 }, { 7, 5, 2 }, { 6, 4, 4 }, { 5, 4, 3 }, { 4, 4, 2 }, { 3, 2, 2 }, { 2, 3, 2 } } };
    for (const auto& [bit, stage, logged] : kByBit)
        if (quest::bit(quest_bits, kQuest, bit)) { state = stage; log = logged; return; }
}

auto GuardianQuest::enter(const QuestBits& quest_bits, int from, int into, bool tome_done) -> bool {
    const int later = tome_done ? 4 : 5;
    bool marks = false;
    if (from == kDocks && state >= 2 && state <= 3 && !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 0xb)) {
        if (log < 3) log = 2;
        quest::state_to(state, later);
        marks = true;
    }
    if (into > 97 && open && state == 0) { state = 1; closing = true; }
    if (into == kDuranceOfHate1) {
        const bool sent = log == 2 || log == 0;
        if (sent) { log = 3; news = true; }
        if (state == 1) quest::state_to(state, later);
        else if (!sent) return marks;
        return true;
    }
    if (into != kDuranceOfHate3) return marks;
    if (log != 4) { log = 4; news = true; }
    if (state != 4 && state != 5) quest::state_to(state, later);
    return true;
}

void GuardianQuest::talk_closed(int npc) {
    if (!closing || npc != kOrmus || !told_pending) return;
    told_pending = closing = false;
    log = 2;
    news = true;
}

void GuardianQuest::said(QuestBits& quest_bits, int npc, int string, bool tome_done) {
    if (!quest::bit(quest_bits, kQuest, 0xb) && quest::bit(quest_bits, kQuest, 0)) return;
    if (npc == kOrmus && string == kTells) { quest::state_to(state, tome_done ? 2 : 3); told_pending = true; return; }
    if (string < kReportFirst || string > kReportLast || !quest::bit(quest_bits, kQuest, 0xb)) return;
    if (quest::bit(quest_bits, kQuest, 13)) { log = 0xd; quest::state_to(state, 7); }   // flag 0 (0x5bc6b1)
    quest::set(quest_bits, kQuest, 0xb, false);
}

auto GuardianQuest::talk(const QuestBits& quest_bits, int npc, int player) const -> std::vector<QuestMsg> {
    int block = -1;
    if (quest::bit(quest_bits, kQuest, 0xb)) block = 5;
    else if (quest::bit(quest_bits, kQuest, 0)) block = rewarded.has(player) ? 6 : -1;
    else if (state > 5) block = quest::bit(quest_bits, kQuest, 13) ? 6 : -1;
    else if (state >= 1) block = state - 1;
    std::vector<QuestMsg> out;
    if (block >= 0)
        for (const auto& entry : kBlocks[block]) if (entry.npc == npc) out.push_back({ entry.string, entry.greet });
    return out;
}

auto GuardianQuest::alert(const QuestBits& quest_bits, int npc) const -> bool {
    if (!quest::bit(quest_bits, kQuest, 0) && npc == kOrmus && state == 1) return true;
    return quest::bit(quest_bits, kQuest, 0xb);
}

}  // namespace d2d::rules
