// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of rite.hpp's functions; their notes are in the header.
#include "rite.hpp"

#include <act5/shared.hpp>
#include <quest.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <utility>
#include <vector>

namespace d2d::rules {

const std::vector<act5_detail::Entry> RiteQuest::kBlocks[6] = {
    { { 515, 20153, true } },
    { { 511, 20157, false }, { 520, 20155, false }, { 513, 20158, false }, { 515, 20154, false }, { 512, 20156, false } },
    { { 511, 20162, false }, { 520, 20160, false }, { 512, 20161, false }, { 513, 20163, false }, { 515, 20159, false } },
    { { 511, 20167, false }, { 520, 20165, false }, { 512, 20166, false }, { 513, 20168, false }, { 515, 20164, false } },
    { { 537, 20002, true }, { 538, 20002, true }, { 539, 20002, true } },
    { { 511, 20167, true }, { 520, 20165, true }, { 512, 20166, true }, { 513, 20168, true }, { 515, 20164, true } },
};

// The player joins (LAB_0058cda0).
auto RiteQuest::join(const QuestBits& quest_bits) -> void {
    open = !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 15);
    if (!open) { stairs_open = true; return; }
    if (quest::bit(quest_bits, kQuest, 3)) { log = 1; state = 3; }
    else if (quest::bit(quest_bits, kQuest, 2)) { log = 1; state = 2; }
}

// A level change (FUN_0058cba0).
auto RiteQuest::enter(QuestBits& quest_bits, int from, int into, int clvl, int difficulty) -> void {
    if (from == act5_detail::kHarrogath && open && state == 2 && !quest::bit(quest_bits, kQuest, 0)) {
        quest::state_to(state, 3);
        if (log != 1) { log = 1; news = true; }
        mark(quest_bits, clvl, difficulty);
    }
    if (into != kSummit) return;
    bool moved = false;
    if (log < 2 && state > 2) { log = 2; news = true; moved = true; }
    if (state < 3) { quest::state_to(state, 3); moved = true; }
    if (moved) mark(quest_bits, clvl, difficulty);
}

// The altar used (OperateFn 65, FUN_0058d310) at mode 0: the Ancients
// speak (FUN_005456a0(20002): heard); state 2 from under, log 3. True
// when they spoke.
auto RiteQuest::altar(QuestBits& quest_bits) -> bool {
    if (altar_mode != 0) return false;
    if (open) {
        if (state >= 4) return false;
        if (state < 2) quest::state_to(state, 2);
        if (log != 3) { log = 3; news = true; }
    }
    altar_mode = 2;
    said(quest_bits, -1, kSpeech, 0, 0);
    return true;
}

// A statue's event 7 (FUN_0058c0e0): its Ancient's superunique to make
// (-1 none).
auto RiteQuest::statue_wakes(int which) -> int {
    if (made >= 3 || statue_mode[std::size_t(which)] == 4) return -1;
    statue_mode[std::size_t(which)] = 4;
    ++made; ++alive; fighting = true;
    return kSuperuniques[std::size_t(which)];
}

// An Ancient fell while they're up (FUN_0058c9a0, before the count):
// its statue's due back, the return timer on (0x58c9da: FUN_00543f10,
// 2 ticks). True: its death missile goes to that statue.
// None counts while a town portal is open there (data +0xc).
auto RiteQuest::ancient_fell(int statue) -> bool {
    if (!heard || !awake || portals != 0) return false;
    returning = true;
    statue_dead[std::size_t(statue)] = true;
    return true;
}

// The return timer's tick (FUN_0058bd50): the statues whose Ancient fell
// go to mode 1 (their event 1 to mode 2 after FrameCnt1), +0x30 2; the
// timer stops. Returns them.
auto RiteQuest::statues_back() -> std::array<bool, 3> {
    returning = false;
    if (!awake) return {};
    const auto back = std::exchange(statue_dead, {});
    for (std::size_t which = 0; which < back.size(); ++which) if (back[which]) statue_mode[which] = 2;
    return back;
}

// An Ancient died (FUN_0058c9a0): true when it was the last, the Rite
// won (state 5, the log 13, the chain); then each player's reward().
auto RiteQuest::ancient_died() -> bool {
    if (!heard || !awake || portals != 0 || alive <= 0) return false;
    if (--alive != 0) return false;
    done = true;
    if (!open) return false;
    quest::state_to(state, 5);
    if (log != 0xd) { log = 0xd; news = true; }
    stairs_open = true;
    return true;
}

// A player's share (FUN_0058c7e0 / FUN_0058c780): on the Summit, of the
// level, not done: bits 13 and 0 and the experience; else bit 14.
// Returns whether the experience is theirs.
auto RiteQuest::reward(QuestBits& quest_bits, bool on_summit, int clvl, int difficulty) const -> bool {
    if (on_summit && level_enough(clvl, difficulty) && !quest::bit(quest_bits, kQuest, 0)) {
        quest::set(quest_bits, kQuest, 13); quest::set(quest_bits, kQuest, 0);
        return true;
    }
    if (!quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 13)) quest::set(quest_bits, kQuest, 14);
    return false;
}

// A town portal opened on the Summit (the Town Portal skill's
// FUN_005be290 -> FUN_0058cf00, each end): not won, one more open and
// reset. True when it reset.
auto RiteQuest::portal_opened() -> bool {
    if (done) return false;
    ++portals;
    return reset();
}

// One closed there (FUN_0058cf50: the pair unlinked by FUN_00535430, or
// its owner back through it, FUN_00584870): the last, heard again, wakes them.
auto RiteQuest::portal_closed() -> void {
    --portals;
    if (portals == 0 && heard) awake = true;
}

// The stairs (OperateFn 66, FUN_0058d400): whether they let the player on.
// 0x58d090: open and not won.
auto RiteQuest::stairs_pass(const QuestBits& quest_bits) const -> bool {
    if (!quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1)) return false;
    return !((open && !done) || (fighting && !done));
}

auto RiteQuest::talk(const QuestBits& quest_bits, int npc) const -> std::vector<QuestMsg> {
    if (!open) return {};
    if (!quest::bit(quest_bits, kQuest, 0)) return state >= 1 && state <= 5 ? act5_detail::block_for(kBlocks[state - 1], npc) : std::vector<QuestMsg>{};
    for (const auto& congrats : kCongrats)
        if (npc == congrats.npc) {
            if (!quest::bit(quest_bits, kQuest, congrats.bit)) return act5_detail::block_for(kBlocks[5], npc);
            if (quest::bit(quest_bits, kQuest, 13)) return act5_detail::block_for(kBlocks[3], npc);
        }
    return {};
}

void RiteQuest::mark(QuestBits& quest_bits, int clvl, int difficulty) const {
    if (quest::bit(quest_bits, kQuest, 0) || !level_enough(clvl, difficulty)) return;
    if (state == 2) quest::set(quest_bits, kQuest, 2);
    if (state == 3) quest::set(quest_bits, kQuest, 3);
}

auto RiteQuest::said(QuestBits& quest_bits, int npc, int string, int clvl, int difficulty) -> bool {
    if (string == kTold) {
        if (npc != kQualKehk || !open || state != 1) return false;
        quest::state_to(state, 2);
        if (log != 1) { log = 1; news = true; }
        mark(quest_bits, clvl, difficulty);
        told_heard = true;
        return false;
    }
    if (string == kSpeech) {
        if (open && state < 4 && log != 3) { log = 3; news = true; }
        if (std::ranges::any_of(statue_mode, [](int mode) { return mode != 0; })) return false;
        statue_mode = { 3, 3, 3 };
        made = alive = 0;
        heard = awake = true;
        return true;
    }
    if (string == kAside) { quest::set(quest_bits, kQuest, 4); return false; }
    for (const auto& congrats : kCongrats) if (npc == congrats.npc && string == congrats.string) quest::set(quest_bits, kQuest, congrats.bit);
    return false;
}

auto RiteQuest::reset() -> bool {
    if (done) return false;
    heard = awake = fighting = returning = false;
    statue_mode = {};
    statue_dead = {};
    made = alive = 0;
    altar_mode = 0;
    return true;
}

}  // namespace d2d::rules
