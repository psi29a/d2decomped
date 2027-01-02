// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of rescue.hpp's functions; their notes are in the header.
#include "rescue.hpp"

#include <act5/shared.hpp>
#include <quest.hpp>

#include <algorithm>
#include <cstddef>
#include <utility>
#include <vector>

namespace d2d::rules {

const std::vector<act5_detail::Entry> RescueQuest::kBlocks[6] = {
    { { 515, 20096, true } },
    { { 511, 20100, false }, { 520, 20098, false }, { 512, 20099, false }, { 513, 20101, false }, { 514, 20102, false }, { 515, 20097, false } },
    { { 511, 20107, false }, { 520, 20105, false }, { 512, 20106, false }, { 513, 20108, false }, { 514, 20109, false }, { 515, 20103, false } },
    { { 511, 20113, false }, { 520, 20111, false }, { 512, 20112, false }, { 513, 20114, false }, { 514, 20115, false }, { 515, 20110, true } },
    { { 511, 20113, false }, { 520, 20111, false }, { 512, 20112, false }, { 513, 20114, false }, { 514, 20115, false }, { 515, 20110, false } },
    { { 515, 20104, false } },
};

// A cage's portal (FUN_005888d0): the dead door's subtile + 2 on x, as
// is (an object's make, FUN_00555230 at 0x588a13, tests no collision);
// cells, the subtile's centre.
auto RescueQuest::portal_spot(int door_x, int door_y) -> std::pair<float, float> {
    return { (float(door_x + 2) + 0.5f) / 5, (float(door_y) + 0.5f) / 5 };
}

// The player joins (LAB_00588470): bit 4 cleared first.
auto RescueQuest::join(QuestBits& quest_bits) -> void {
    quest::set(quest_bits, kQuest, 4, false);
    open = !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 15);
    if (!open || quest::bit(quest_bits, kQuest, 1)) return;
    if (quest::bit(quest_bits, kQuest, 3)) { state = 3; log = 1; }
    else if (quest::bit(quest_bits, kQuest, 2)) { state = 2; log = 1; }
}

// A cage comes up (InitFn 62, FUN_005886a0) at (x, y) subtiles: state 2
// if under, the log 1 at 0 (under five dead); a slot of its own (none
// when three are up or one's at that spot). The World then makes its
// prisoners (FUN_00588600: up to 25 tries for five within 5 of it) and
// calls prisoner_made.
// FUN_00588c50, the count FUN_00544190 puts in its S->C 0x5d for word 0x24
// (flags 0x20, +4): five for each cage not up (+0x86..+0x88), and the made
// (+0xa4) neither freed (+0xac) nor dead (+0xa8); never under 0.
auto RescueQuest::left() const -> int {
    int count = 0;
    for (const auto& held : cages) count += held.raised ? 0 : kPerCage;
    return std::max(count + made - freed - dead, 0);
}

auto RescueQuest::cage(int x, int y) -> int {
    if (!open) return -1;
    if (state < 2) quest::state_to(state, 2);
    if (log == 0 && dead < kFail) { log = 1; news = true; }
    int slot = 0;
    while (slot < kCages && cages[std::size_t(slot)].raised) {
        if (cages[std::size_t(slot)].x == x && cages[std::size_t(slot)].y == y) return -1;
        ++slot;
    }
    if (slot == kCages) return -1;
    auto& made_cage = cages[std::size_t(slot)];
    made_cage.raised = true; made_cage.x = x; made_cage.y = y;
    return slot;
}

// A level change (FUN_00588200): into the Highlands / Plateau, or out of
// Harrogath at 2.
auto RescueQuest::enter(QuestBits& quest_bits, int from, int into, int player) -> void {
    if ((into == act5_detail::kFrigidHighlands || into == act5_detail::kArreatPlateau) && open && dead < kFail) {
        const bool moved = state == 1 || state == 2;
        if (moved) quest::state_to(state, 3);
        if (log == 0) { log = 1; news = true; closed_hook = false; }
        else if (!moved) return;
        act5_detail::mark(quest_bits, kQuest, state);
        return;
    }
    if (from == act5_detail::kHarrogath) paid.remove(player);   // FUN_00545310, before the state's test
    if (from == act5_detail::kHarrogath && state == 2 && !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1)) {
        quest::state_to(state, 3);
        act5_detail::mark(quest_bits, kQuest, state);
        if (log == 0 && open && dead < kFail) { log = 1; news = true; closed_hook = false; }
    }
}

// A door broke (FUN_00588040's 0x1b2 branch): these living prisoners
// within 15 of it freed.
auto RescueQuest::door_broken(QuestBits& quest_bits, const std::vector<int>& near_ids) -> void {
    if (!open) return;
    for (const int id : near_ids) { freed_ids.push_back(id); ++freed; }
    failed(quest_bits);
}

// A prisoner died (FUN_00588040): one freed counts gone from its cage;
// one caged is dead (five fail it), and gone too.
auto RescueQuest::prisoner_died(QuestBits& quest_bits, int id) -> void {
    if (!open) return;
    if (std::ranges::contains(freed_ids, id)) { went(cage_of(id)); return; }
    ++dead;
    failed(quest_bits);
    went(cage_of(id));
}

auto RescueQuest::portal_opened(QuestBits& quest_bits, int slot) -> void {
    cages[std::size_t(slot)].portal = true;
    if (made != dead + freed || !std::ranges::all_of(cages, &Cage::raised)) {
        quest::set(quest_bits, kQuest, 4);
        if (dead < kFail) { log = 2; news = true; }
        told_heard = false;
        return;
    }
    if (freed < 12) { someone_else(quest_bits); return; }
    log = 3; news = true;
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return;
    quest::set(quest_bits, kQuest, 13); quest::set(quest_bits, kQuest, 1);
    quest::set(quest_bits, kQuest, freed == 15 ? 5 : freed == 14 ? 6 : 7);
}

// Qual-Kehk's talk closes (LAB_00587a30, while the record keeps it): log 1 after 20096.
auto RescueQuest::talk_closed(int npc) -> void {
    if (npc == kQualKehk && closed_hook && dead < kFail && std::exchange(told_heard, false)) { log = 1; news = true; closed_hook = false; }
}

auto RescueQuest::said(QuestBits& quest_bits, int npc, int string, int player) -> Heard {
    Heard out;
    if (npc != kQualKehk) return out;
    if (string == kTold) { told_heard = true; quest::state_to(state, 2); act5_detail::mark(quest_bits, kQuest, state); return out; }
    if (string != kReward || !quest::bit(quest_bits, kQuest, 1)) return out;
    if (quest::bit(quest_bits, kQuest, 13)) {
        if (state != 5) { quest::state_to(state, 5); log = 13; out.chain = true; }
        closed_hook = false;
    }
    out.runes = quest::bit(quest_bits, kQuest, 6) ? 2 : quest::bit(quest_bits, kQuest, 7) ? 1 : 3;
    quest::set(quest_bits, kQuest, 0); quest::set(quest_bits, kQuest, 1, false);
    act5_detail::clear_steps(quest_bits, kQuest);
    paid.add(player);                                            // FUN_00545200, the runes given
    return out;
}

auto RescueQuest::talk(const QuestBits& quest_bits, int npc, int player) const -> std::vector<QuestMsg> {
    if (quest::bit(quest_bits, kQuest, 1)) return act5_detail::block_for(kBlocks[3], npc);
    if (paid.has(player)) return act5_detail::block_for(kBlocks[4], npc);   // FUN_005452c0: paid in this game, still in Harrogath
    if (quest::bit(quest_bits, kQuest, 0) || (state > 3 && !quest::bit(quest_bits, kQuest, 13)) || !open || state < 1 || state > 5) return {};
    if (state == 3 && npc == kQualKehk && quest::bit(quest_bits, kQuest, 4)) return act5_detail::block_for(kBlocks[5], npc);
    return act5_detail::block_for(kBlocks[state - 1], npc);
}

// The "!" (FUN_00588340): Qual-Kehk, and every prisoner till it's done.
auto RescueQuest::alert(const QuestBits& quest_bits, int npc) const -> bool {
    if (npc == kPrisoner) return !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1);
    if (npc != kQualKehk) return false;
    if (state == 1) return !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1);
    return quest::bit(quest_bits, kQuest, 1);
}

// A party member's share of it, 12 or more freed (FUN_00587e60): in act 5,
// neither done nor due: bits 13, 1 and 5 / 6 / 7 by the count.
auto RescueQuest::party_share(QuestBits& quest_bits) const -> void {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return;
    quest::set(quest_bits, kQuest, 13); quest::set(quest_bits, kQuest, 1);
    quest::set(quest_bits, kQuest, freed == 15 ? 5 : freed == 14 ? 6 : 7);
}

auto RescueQuest::cage_of(int id) const -> int {
    for (int slot = 0; slot < kCages; ++slot)
        if (std::ranges::contains(cages[std::size_t(slot)].ids, id)) return slot;
    return -1;
}

void RescueQuest::went(int slot) {
    if (slot < 0) return;
    if (++cages[std::size_t(slot)].gone >= kPerCage) cages[std::size_t(slot)].emptied = true;
}

void RescueQuest::failed(QuestBits& quest_bits) {
    if (dead < kFail || log == 0xc) return;
    log = 0xc; news = true; told_heard = false;
    someone_else(quest_bits);
}

void RescueQuest::someone_else(QuestBits& quest_bits) {
    if (!quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1) && !quest::bit(quest_bits, kQuest, 13)) quest::set(quest_bits, kQuest, 14);
}

}  // namespace d2d::rules
