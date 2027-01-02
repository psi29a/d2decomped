// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of blackened_temple.hpp's functions; their notes are in the header.
#include "blackened_temple.hpp"

#include <act3/khalim.hpp>
#include <act3/lam_esen.hpp>
#include <quest.hpp>

#include <algorithm>
#include <vector>

namespace d2d::rules {

const std::vector<BlackenedTempleQuest::E> BlackenedTempleQuest::kBlocks[7] = {
    { { 255, 594, true } },
    { { 254, 595, false }, { 255, 597, false }, { 264, 599, false }, { 252, 601, false }, { 253, 603, false }, { 245, 605, false }, { 297, 607, false } },
    { { 254, 596, false }, { 255, 598, false }, { 264, 600, false }, { 252, 602, false }, { 253, 604, false }, { 245, 606, false }, { 297, 608, false } },
    { { 254, 609, false }, { 255, 611, false }, { 264, 612, false }, { 252, 614, false }, { 253, 616, false }, { 245, 618, false }, { 297, 619, false } },
    { { 254, 610, false }, { 264, 613, false }, { 252, 615, false }, { 253, 617, false }, { 297, 620, false } },
    { { 254, 621, false }, { 255, 622, false }, { 264, 623, false }, { 252, 624, false }, { 253, 625, false }, { 245, 626, true }, { 297, 627, false } },
    { { 254, 621, false }, { 255, 622, false }, { 264, 623, false }, { 252, 624, false }, { 253, 625, false }, { 245, 626, false }, { 297, 627, false } },
};

void BlackenedTempleQuest::mark(QuestBits& quest_bits) const {
    if (quest::bit(quest_bits, kQuest, 0)) return;
    if (state == 2 || state == 3) quest::set(quest_bits, kQuest, 2);
    if (council_seen) quest::set(quest_bits, kQuest, 3);
}

void BlackenedTempleQuest::join(QuestBits& quest_bits, QuestBits& game_bits) {
    if (quest::bit(quest_bits, KhalimQuest::kQuest, 0)) orb_broken = true;
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 4)) { quest::set(game_bits, kQuest, 13); open = false; return; }
    const bool tome = quest::bit(quest_bits, LamEsenQuest::kQuest, 0);
    if (quest::bit(quest_bits, kQuest, 3)) { log = 3; state = tome ? 4 : 5; }
    else if (quest::bit(quest_bits, kQuest, 2)) { log = 2; state = tome ? 2 : 3; }
}

auto BlackenedTempleQuest::enter(const QuestBits& quest_bits, int from, int into, bool tome_done) -> bool {
    if (into == kCauseway && open && state == 0) { state = 1; closing = true; }
    if (from != kDocks || state < 2 || state > 3 || quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 4)) return false;
    if (log < 3) log = 2;
    quest::state_to(state, tome_done ? 4 : 5);
    return true;
}

auto BlackenedTempleQuest::council_made_one(int unit_id, bool tome_done) -> bool {
    if (!open) return false;
    council_seen = true;
    if (council_made.size() >= 6 || std::ranges::contains(council_made, unit_id)) return false;
    council_made.push_back(unit_id);
    council = int(council_made.size());
    const int shown = state <= 1 ? 1 : 3;
    if (log != shown) { log = shown; news = true; }
    quest::state_to(state, tome_done ? 4 : 5);
    return true;
}

auto BlackenedTempleQuest::talk_closed(int npc) -> bool {
    if (!closing || npc != kOrmus || !told_pending) return false;
    told_pending = closing = false;
    log = 2;
    news = true;
    return true;
}

auto BlackenedTempleQuest::council_died(QuestBits& game_bits) -> Death {
    Death out;
    if (!flail_dropped) {   // the flail round stays open until the caller sets flail_dropped from the flails that landed (FUN_00559a30)
        out.flail_round = true;
        out.flails = flails_wanted;
    } else if (!cube_dropped) {
        cube_dropped = true;
        out.cubes = cubes_wanted;
    }
    if (!open || council <= 0 || --council != 0) return out;
    out.last = true;
    quest::state_to(state, orb_broken ? 7 : 6);
    log = orb_broken ? 0xd : 4;   // flag 1 (0x5bbdb3)
    news = true;
    quest::set(game_bits, kQuest, 13);
    return out;
}

auto BlackenedTempleQuest::council_credit(QuestBits& quest_bits, bool by_kill, bool khalim_done) -> bool {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 4)) return false;
    if (!by_kill) { quest::set(quest_bits, kQuest, 14); return false; }
    quest::set(quest_bits, kQuest, khalim_done ? 0 : 4);
    quest::set(quest_bits, kQuest, 13);
    return true;
}

auto BlackenedTempleQuest::hit_orb(QuestBits& quest_bits) -> bool {
    if (++orb_hits < 2 || orb_broken) return false;
    quest::set(quest_bits, KhalimQuest::kQuest, 0);
    quest::set(quest_bits, KhalimQuest::kQuest, 13);
    if (quest::bit(quest_bits, kQuest, 4) && !quest::bit(quest_bits, kQuest, 0)) quest::set(quest_bits, kQuest, 0);
    orb_broken = true;
    return true;
}

auto BlackenedTempleQuest::said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string, bool tome_done, int player) -> bool {
    if (quest::bit(quest_bits, kQuest, 0)) return false;
    if (npc == kOrmus && string == kTells) { quest::state_to(state, tome_done ? 2 : 3); told_pending = true; return false; }
    if (npc != kCain || string != kDone || !quest::bit(quest_bits, kQuest, 4)) return false;
    const bool parts_go = quest::bit(quest_bits, KhalimQuest::kQuest, 0);
    if (quest::bit(quest_bits, kQuest, 13) && state != 7) { quest::set(game_bits, kQuest, 13); log = 0xd; quest::state_to(state, 7); }   // flag 0 (0x5bb35c)
    quest::set(quest_bits, kQuest, 0);
    quest::set(quest_bits, kQuest, 4, false);
    rewarded.add(player);
    return parts_go;
}

auto BlackenedTempleQuest::talk(const QuestBits& quest_bits, int npc, int player) const -> std::vector<QuestMsg> {
    int block = -1;
    if (quest::bit(quest_bits, kQuest, 4)) block = orb_broken ? -1 : 5;
    else if (quest::bit(quest_bits, kQuest, 0) && !rewarded.has(player)) block = -1;
    else if (state > 5) block = quest::bit(quest_bits, kQuest, 13) ? 6 : -1;
    else if (open && state >= 1) block = state - 1;
    std::vector<QuestMsg> out;
    if (block >= 0)
        for (const auto& entry : kBlocks[block]) if (entry.npc == npc) out.push_back({ entry.string, entry.greet });
    return out;
}

auto BlackenedTempleQuest::alert(const QuestBits& quest_bits, int npc) const -> bool {
    if (quest::bit(quest_bits, kQuest, 0)) return false;
    if (npc == kOrmus) return state == 1;
    if (npc == kCain) return quest::bit(quest_bits, kQuest, 4) && !orb_broken;
    return false;
}

}  // namespace d2d::rules
