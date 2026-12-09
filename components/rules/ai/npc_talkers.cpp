// SPDX-License-Identifier: GPL-3.0-or-later
#include "npc_talkers.hpp"

#include <algorithm>
#include <iterator>
#include <vector>

namespace d2d::rules {

namespace {

auto find_talker(std::vector<NpcTalkers::Talker>& talkers, int id) {
    return std::ranges::find(talkers, id, &NpcTalkers::Talker::id);
}

}  // namespace

// FUN_00572c10 (EAX npc, EBX talker, stack game, cell, arg): refused while
// the talker is with a unit already (FUN_00554d00: unit +0x6c set and +100
// found), for an NPC in mode 0 (DT) or 0xc (DD), and for a busy talker
// (FUN_00535060 answers exactly 1); an NPC without MonStats' interact bit
// (FUN_00457490(class, 9)) answers 1 and adds no one; Tristram's Cain
// (class 0x92) adds no one once a1q4's +0x93 is set (FUN_00594610); a talker
// listed already answers 1. Else a node {talker, state 0} goes on the head
// (MonsterAI.cpp line 0x1c7). tools/emu/npc_talkers.py.
Join NpcTalkers::add(int id, const TalkGate& gate) {
    if (gate.interacting || gate.dying || gate.busy) return Join::refused;
    if (!gate.talks) return Join::kept;
    if (gate.cain_done) return Join::refused;
    if (find_talker(talkers, id) != talkers.end()) return Join::kept;
    talkers.insert(talkers.begin(), Talker{ id, 0 });
    return Join::added;
}

// FUN_00572e60 (EDX talker, stack arg, cell), from C->S 0x2f (FUN_0054b930):
// the talker's first node in state 0 goes to 1 (then FUN_00578e70).
bool NpcTalkers::mark(int id) {
    const auto talker = find_talker(talkers, id);
    if (talker == talkers.end() || talker->state != 0) return false;
    talker->state = 1;
    return true;
}

// FUN_00572f20 (ECX game, EDX talker, stack npc, cell), from C->S 0x30
// (FUN_0054b9f0): the first node of the talker in state 1 or more is
// unlinked, its interaction reset (FUN_00554190, when FUN_00554100 says it
// is one), and with the list then empty the gamble list goes
// (FUN_00537190); one in state 0 is unlinked and reset only. A node in a
// state below 0 is passed over (none is made).
NpcTalkers::Ended NpcTalkers::end(int id) {
    for (auto talker = talkers.begin(); talker != talkers.end(); ++talker) {
        if (talker->id != id || talker->state < 0) continue;
        const bool chatting = talker->state >= 1;
        talkers.erase(talker);
        return { .reset = true, .gambles_go = chatting && talkers.empty() };
    }
    return {};
}

// FUN_00572e00 (ECX game, EDX talker, stack cell): the first node with the
// talker unlinked (line 0x229); a null cell or no match does nothing.
void NpcTalkers::remove(int id) {
    if (const auto talker = find_talker(talkers, id); talker != talkers.end()) talkers.erase(talker);
}

// FUN_00572da0: the nodes with a non-zero talker.
int NpcTalkers::count() const {
    return static_cast<int>(std::ranges::count_if(talkers, [](const Talker& talker) { return talker.id != 0; }));
}

// FUN_00572dc0: one node with a non-zero talker.
bool NpcTalkers::any() const {
    return std::ranges::any_of(talkers, [](const Talker& talker) { return talker.id != 0; });
}

// FUN_00572de0.
bool NpcTalkers::has(int id) const {
    return std::ranges::find(talkers, id, &Talker::id) != talkers.end();
}

// FUN_00573180 (ECX game, EDX npc, stack callback, flag), with flag 0: each
// node's talker told (FUN_0053d6d0, DL 0x62) and reset (FUN_00554190),
// the node released (line 0x36b), then the cell zeroed.
std::vector<int> NpcTalkers::clear() {
    std::vector<int> ids;
    ids.reserve(talkers.size());
    std::ranges::transform(talkers, std::back_inserter(ids), &Talker::id);
    talkers.clear();
    return ids;
}

}  // namespace d2d::rules
