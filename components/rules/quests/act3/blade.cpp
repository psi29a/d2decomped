// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of blade.hpp's functions; their notes are in the header.
#include "blade.hpp"

#include <quest.hpp>

#include <utility>
#include <vector>

namespace d2d::rules {

const std::vector<BladeQuest::E> BladeQuest::kBlocks[7] = {
    { { 253, 571, true } },
    { { 254, 572, false }, { 255, 573, false }, { 264, 574, false }, { 252, 575, false }, { 253, 576, false }, { 245, 577, false }, { 297, 578, false } },
    { { 254, 579, false }, { 255, 580, false }, { 264, 581, false }, { 252, 582, false }, { 253, 583, false }, { 245, 584, false }, { 297, 585, false } },
    { { 254, 586, false }, { 255, 587, true }, { 264, 588, false }, { 253, 590, false }, { 245, 591, false }, { 297, 592, false } },
    { { 264, 588, false }, { 254, 586, false }, { 245, 591, false }, { 297, 592, false } },
    { { 264, 588, false }, { 252, 589, true }, { 254, 586, false }, { 245, 591, false }, { 297, 592, false } },
    { { 255, 593, true } },
};

void BladeQuest::mark(QuestBits& quest_bits, bool has_gidbinn) const {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 6)) return;
    if (has_gidbinn) { quest::set(quest_bits, kQuest, 5); return; }
    if (!found) { if (state == 2) quest::set(quest_bits, kQuest, 3); return; }
    quest::set(quest_bits, kQuest, 4);
    if (!quest::bit(quest_bits, kQuest, 3)) quest::set(quest_bits, kQuest, 2);
}

void BladeQuest::join(QuestBits& quest_bits, bool has_gidbinn) {
    if (quest::bit(quest_bits, kQuest, 0)) { stand_done = true; return; }
    if (has_gidbinn) { state = log = 4; return; }
    if (quest::bit(quest_bits, kQuest, 6)) {
        stand_done = true; state = 5;
        if (!quest::bit(quest_bits, kQuest, 7)) { log = 5; return; }
        if (quest::bit(quest_bits, kQuest, 8)) { quest::set(quest_bits, kQuest, 0); open = false; return; }
        log = 6;
        return;
    }
    if (quest::bit(quest_bits, kQuest, 5)) { state = 3; log = 2; }
    if (quest::bit(quest_bits, kQuest, 4) || quest::bit(quest_bits, kQuest, 3)) { state = 2; log = 2; }
    else if (quest::bit(quest_bits, kQuest, 2)) { state = 3; log = 1; }
}

auto BladeQuest::chain() -> bool {
    if (!open || state == 5) return false;
    if (state == 0) state = 1;
    return true;
}

void BladeQuest::missed(QuestBits& quest_bits, bool has_gidbinn) {
    for (const int bit : { 0, 6, 8, 7 }) if (quest::bit(quest_bits, kQuest, bit)) return;
    if (!has_gidbinn) quest::set(quest_bits, kQuest, 14);
}

void BladeQuest::enter(QuestBits& quest_bits, int from, int into, bool has_gidbinn) {
    if (into == kFlayerJungle && open && state == 0) state = 1;
    if (from == kDocks && state == 2 && !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 15)) { quest::state_to(state, 3); mark(quest_bits, has_gidbinn); }
}

auto BladeQuest::use_altar(const QuestBits& quest_bits) -> bool {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 7) || quest::bit(quest_bits, kQuest, 8) || !open) return false;
    if (state == 0) state = 1;
    const bool first = !used;
    used = true;
    return first;
}

auto BladeQuest::killed(int unit_id) -> bool {
    if (!spawned || !open || unit_id != guardian) return false;
    found = true;
    guardian = -1;
    return true;
}

auto BladeQuest::picked_up(QuestBits& quest_bits) -> bool {
    if (!open) return false;
    quest::state_to(state, 4);
    log = 3;
    news = true;
    mark(quest_bits, true);
    if (quest::bit(quest_bits, kQuest, 9)) return false;
    quest::set(quest_bits, kQuest, 9);
    return true;
}

auto BladeQuest::talk(const QuestBits& quest_bits, int npc, bool has_gidbinn, int player) const -> std::vector<QuestMsg> {
    int block = -1;
    const bool carried = quest::bit(quest_bits, kQuest, 5), given = quest::bit(quest_bits, kQuest, 6), merc = quest::bit(quest_bits, kQuest, 7), ring = quest::bit(quest_bits, kQuest, 8);
    if (quest::bit(quest_bits, kQuest, 0)) block = rewarded.has(player) ? 4 : -1;
    else if (has_gidbinn && carried && !ring) block = 3;
    else if (given) {
        if (npc == kAsheara) block = !merc ? 5 : ring ? -1 : 6;
        else if (npc == kOrmus) block = !ring ? 6 : !merc ? 5 : -1;
        else block = !merc ? 5 : ring ? -1 : 6;
    } else if (carried) block = 4;
    else if (state >= 1 && state <= 3 && !has_gidbinn) block = state - 1;
    std::vector<QuestMsg> out;
    if (block >= 0)
        for (const auto& entry : kBlocks[block]) if (entry.npc == npc) out.push_back({ entry.string, entry.greet });
    return out;
}

void BladeQuest::party_credit(QuestBits& quest_bits, bool in_act3) {
    for (const int bit : { 0, 6, 8, 7 }) if (quest::bit(quest_bits, kQuest, bit)) return;
    if (in_act3) quest::set(quest_bits, kQuest, 6);
}

auto BladeQuest::alert(const QuestBits& quest_bits, int npc, bool has_gidbinn) const -> bool {
    if (quest::bit(quest_bits, kQuest, 0)) return false;
    if (npc == kHratli) return !has_gidbinn && state == 1;
    if (npc == kOrmus) return has_gidbinn || (quest::bit(quest_bits, kQuest, 6) && !quest::bit(quest_bits, kQuest, 8));
    if (npc == kAsheara) return quest::bit(quest_bits, kQuest, 6) && !quest::bit(quest_bits, kQuest, 7);
    return false;
}

auto BladeQuest::said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string, bool has_gidbinn, int player) -> Heard {
    Heard out;
    if (quest::bit(quest_bits, kQuest, 0)) return out;
    if (npc == kHratli && string == kHratliTells) { quest::state_to(state, 2); told_pending = true; }
    if (npc == kOrmus && string == kOrmusTakes) {
        if (has_gidbinn && quest::bit(quest_bits, kQuest, 5) && !quest::bit(quest_bits, kQuest, 8)) { out.takes_gidbinn = true; ormus_took = true; quest::set(quest_bits, kQuest, 6); }
        log = 0xd;   // flag 0 (0x5b934b)
        if (open) { quest::set(game_bits, kQuest, 13); quest::state_to(state, 5); }
    }
    auto both = [&] { if (quest::bit(quest_bits, kQuest, 7) && quest::bit(quest_bits, kQuest, 8)) { quest::set(quest_bits, kQuest, 13); quest::set(quest_bits, kQuest, 0); rewarded.add(player); } };
    if (npc == kOrmus && string == kOrmusRing && quest::bit(quest_bits, kQuest, 6) && !quest::bit(quest_bits, kQuest, 8)) { quest::set(quest_bits, kQuest, 8); out.ring = true; both(); }
    if (npc == kAsheara && string == kAshearaMerc && !quest::bit(quest_bits, kQuest, 7)) { quest::set(quest_bits, kQuest, 7); out.merc = true; both(); }
    return out;
}

void BladeQuest::talk_closed(QuestBits& quest_bits, int npc, bool has_gidbinn) {
    if (npc == kHratli && told_pending) { told_pending = false; log = 2; news = true; mark(quest_bits, has_gidbinn); }
    if (npc == kOrmus && std::exchange(ormus_took, false)) to_stand = true;
}

void BladeQuest::at_stand(bool stand_found) {
    to_stand = false;
    if (stand_found) stand_done = true;
}

auto BladeQuest::log_state(const QuestBits& quest_bits, bool has_gidbinn) const -> int {
    if (!quest::bit(quest_bits, 0xf, 0)) return 0;
    if (quest::bit(quest_bits, kQuest, 0)) return quest::bit(quest_bits, kQuest, 13) ? 0xd : 0xb;
    if (has_gidbinn) return 4;
    if (!quest::bit(quest_bits, kQuest, 6)) {
        if (quest::bit(quest_bits, kQuest, 4)) return found ? 3 : 2;
        if (quest::bit(quest_bits, kQuest, 3)) return 2;
        return quest::bit(quest_bits, kQuest, 2) ? 1 : 0;
    }
    if (!quest::bit(quest_bits, kQuest, 7)) return 5;
    return quest::bit(quest_bits, kQuest, 8) ? 0 : 6;
}

}  // namespace d2d::rules
