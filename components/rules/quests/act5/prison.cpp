// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of prison.hpp's functions; their notes are in the header.
#include "prison.hpp"

#include <act5/shared.hpp>
#include <quest.hpp>
#include <quest_clock.hpp>

#include <algorithm>
#include <array>
#include <utility>
#include <vector>

namespace d2d::rules {

const std::array<std::array<std::vector<const char*>, 7>, 3> PrisonQuest::kAnyaItems{ {
    { { { "am1", "am2", "am3", "am4", "am5" }, { "ob1", "ob2", "ob3", "ob4", "ob5" }, { "ne1", "ne2", "ne3", "ne4", "ne5" }, { "pa1", "pa2", "pa3", "pa4", "pa5" },
        { "ba1", "ba2", "ba3", "ba4", "ba5" }, { "dr1", "dr2", "dr3", "dr4", "dr5" }, { "ktr", "wrb", "axf", "ces", "clw", "btl", "skr" } } },
    { { { "am6", "am7", "am8", "am9", "ama" }, { "ob6", "ob7", "ob8", "ob9", "oba" }, { "ne6", "ne7", "ne8", "ne9", "nea" }, { "pa6", "pa7", "pa8", "pa9", "paa" },
        { "ba6", "ba7", "ba8", "ba9", "baa" }, { "dr6", "dr7", "dr8", "dr9", "dra" }, { "9ar", "9wb", "9xf", "9cs", "9lw", "9tw", "9qr" } } },
    { { { "amb", "amc", "amd", "ame", "amf" }, { "obb", "obc", "obd", "obe", "obf" }, { "neb", "nec", "ned", "nee", "nef" }, { "pab", "pac", "pad", "pae", "paf" },
        { "bab", "bac", "bad", "bae", "baf" }, { "drb", "drc", "drd", "dre", "drf" }, { "7ar", "7wb", "7xf", "7cs", "7lw", "7tw", "7qr" } } },
} };

const std::vector<act5_detail::Entry> PrisonQuest::kBlocks[7] = {
    { { 513, 20116, true } },
    { { 511, 20119, false }, { 520, 20118, false }, { 513, 20117, false }, { 514, 20120, false }, { 515, 20121, false } },
    { { 511, 20124, false }, { 520, 20123, false }, { 513, 20122, false }, { 514, 20125, false }, { 515, 20126, false } },
    { { 511, 20129, false }, { 520, 20128, false }, { 527, 20131, true }, { 513, 20127, true }, { 515, 20130, false } },
    { { 511, 20129, false }, { 520, 20128, false }, { 515, 20130, false } },
    { { 511, 20134, false }, { 520, 20133, false }, { 512, 20136, true }, { 513, 20132, true }, { 515, 20135, false } },
    { { 511, 20134, false }, { 520, 20133, false }, { 512, 20136, false }, { 513, 20132, false }, { 515, 20135, false } },
};

// The player joins (FUN_0058a110).
// A later player joins (+0xd8, LAB_0058a1e0): the potion they carry
// counts (FUN_00558110 'ice ', then data +0xd8 + 1 at 0x58a1fc; the first
// player's FUN_0058a110 sets it to 1); with this one shut or past state 4 and
// a5q4 open (record 0x22 +9, 0x58a212), a joiner with none of bits 1, 6
// and 0 gets a5q4's bit 14 (0x58a262).
auto PrisonQuest::join_more(QuestBits& quest_bits, bool betrayal_open, bool carries_potion) -> void {
    if (carries_potion) ++potions;
    if ((!open || state >= 5) && betrayal_open && !quest::bit(quest_bits, kQuest, 1) && !quest::bit(quest_bits, kQuest, 6) && !quest::bit(quest_bits, kQuest, 0))
        quest::set(quest_bits, kQuest + 1, 14);
}

auto PrisonQuest::join(const QuestBits& quest_bits, bool carries_potion) -> void {
    if (carries_potion) potions = 1;
    open = !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 15);
    if (!open) { anya = 2; town_left = true; return; }
    if (quest::bit(quest_bits, kQuest, 3)) { state = 3; log = 1; }
    else if (quest::bit(quest_bits, kQuest, 2)) { state = 2; log = 1; }
    if (potions) { state = 3; log = 4; }
}

// A level change (FUN_00589d80).
auto PrisonQuest::enter(QuestBits& quest_bits, int from, int into) -> Entered {
    Entered entered;
    if (into == act5_detail::kArreatPlateau) {
        if (open && state == 0) { state = 1; leave_town(); }
    } else if ((into == act5_detail::kCrystallinePassage || into == act5_detail::kFrozenRiver) && open) {
        const bool moved = state <= 2, first = log == 0;
        if (moved) quest::state_to(state, 3);
        if (first) { log = 1; news = true; }
        if (first || moved) entered.marks = state;
        leave_town();
    }
    if (from == act5_detail::kHarrogath && state == 2) {
        if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return entered;   // 0x589e57, 0x589e6f: before Nihlathak's levels
        quest::state_to(state, 3);
        if (log == 0) { log = 1; news = true; }
        entered.marks = state;
    }
    if (into >= act5_detail::kNihlathaksTemple && into <= act5_detail::kHallsOfVaught && open && state < 5) {
        entered.shut = true;
        state = 6; anya = 2; town_left = true;
    }
    share(quest_bits, entered);
    return entered;
}

// 0x5898d0..0x5898ff: normal's, but in Nightmare and Hell theirs in a single player game (game +0x6a 3) or past level 45 / 65.
auto PrisonQuest::anya_item_table(int difficulty, int level, bool single_player) -> int {
    if (difficulty == 1) return single_player || level > 45 ? 1 : 0;
    if (difficulty == 2) return single_player || level > 65 ? 2 : 0;
    return 0;
}

// FUN_005537d0's walks in FUN_00589d80: 0x588f10 marks a player with the state, 0x589aa0 gives bit 14.
auto PrisonQuest::share(QuestBits& quest_bits, const Entered& entered) -> void {
    act5_detail::mark(quest_bits, kQuest, entered.marks);
    if (entered.shut && !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1) && !quest::bit(quest_bits, kQuest, 13)) quest::set(quest_bits, kQuest, 14);
}

// Fana used (OperateFn 67, FUN_0058abc0). Without the potion she says
// 20131 (FUN_005456a0: heard, below; the log 3 from 1); with it, it's
// taken: state 5, bits 13 and 1, log 5, her thaw (once). Returns whether
// the potion was used.
auto PrisonQuest::thaw(QuestBits& quest_bits, bool carries_potion) -> bool {
    if (!carries_potion) { heard_no_potion(); if (log == 1) { log = 3; news = true; } return false; }
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return false;
    --potions;
    quest::state_to(state, 5); anya = 1;
    quest::set(quest_bits, kQuest, 13); quest::set(quest_bits, kQuest, 1);
    log = 5; news = true;
    if (!thawing) { thawing = true; thaw_step = 0; thaw_steps = 0; }
    return true;
}

// A quest-clock step. The thaw's timer (1 tick, queued by FUN_0058abc0
// at 0x58ad52) returns 0 at its first run, so it runs every 2 steps:
// true when it runs.
auto PrisonQuest::thaw_quest_step() -> bool {
    if (!thawing || ++thaw_steps < quest_timer_steps(1)) return false;
    thaw_steps = 0;
    return true;
}

// The thaw's timer (FUN_0058aab0), a run each: 1 fana's mode 2; 2 she's
// drehyaiced, the chain on. Returns the step done (0 none).
auto PrisonQuest::thaw_tick() -> int {
    if (!thawing) return 0;
    if (++thaw_step >= 2) thawing = false;
    return thaw_step;
}

// The Scroll of Resistance used (C->S 0x20, its branch at 0x55e4b4): bit 8
// (FUN_0065c310) and not bit 7, else nothing (0x55e433); bit 7 set
// (FUN_0065c360), FUN_0058a0a0 grants the resistances (scroll_resist) and
// the scroll goes (FUN_0055e000).
auto PrisonQuest::read_scroll(QuestBits& quest_bits) -> bool {
    if (!quest::bit(quest_bits, kQuest, 8) || quest::bit(quest_bits, kQuest, 7)) return false;
    quest::set(quest_bits, kQuest, 7);
    return true;
}

// FUN_0058a0a0: 10 for each of the player's three quest words (FUN_006221a0
// +0x10 / +0x14 / +0x18) with bit 7; FUN_00589ff0 puts it in a stat list of
// its own on stats 39 / 41 / 43 / 45 (fire, lightning, cold, poison resist),
// not saved: run at the read and as an expansion game is joined (0x539a1b,
// game +0x70).
auto PrisonQuest::scroll_resist(const std::array<QuestBits, 3>& by_difficulty) -> int {
    return 10 * int(std::ranges::count_if(by_difficulty, [](const QuestBits& quest_bits) { return quest::bit(quest_bits, kQuest, 7); }));
}

// Malah's talk closes (FUN_00588f80).
auto PrisonQuest::talk_closed(int npc) -> void {
    if (npc != kMalah) return;
    if (std::exchange(told_heard, false)) { log = 1; news = true; }
    if (open && potion_heard && log < 4) { log = 4; news = true; potion_heard = false; }
}

auto PrisonQuest::talk(const QuestBits& quest_bits, int npc, bool carries_potion) const -> std::vector<QuestMsg> {
    if (npc == kFrozen) return {};
    if (npc == kMalah && state == 4) return !carries_potion && potions == 0 ? act5_detail::block_for(kBlocks[3], npc) : std::vector<QuestMsg>{};
    if (quest::bit(quest_bits, kQuest, 1)) {
        if ((npc == kAnya && quest::bit(quest_bits, kQuest, 9)) || (npc == kMalah && quest::bit(quest_bits, kQuest, 8))) return {};
        return act5_detail::block_for(kBlocks[5], npc);
    }
    if (quest::bit(quest_bits, kQuest, 0) || (state > 4 && !quest::bit(quest_bits, kQuest, 13)) || !open || state < 1 || state > 6) return {};
    return act5_detail::block_for(kBlocks[state - 1], npc);
}

// The "!" (FUN_00589f10).
auto PrisonQuest::alert(const QuestBits& quest_bits, int npc, bool carries_potion) const -> bool {
    if (npc == kMalah) {
        if (quest::bit(quest_bits, kQuest, 1) && !quest::bit(quest_bits, kQuest, 8)) return true;
        if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return false;
        return state == 1 || (state == 4 && potions == 0);
    }
    if (npc == kFrozen) return open && state <= 4 && !carries_potion;
    return npc == kAnya && quest::bit(quest_bits, kQuest, 1) && !quest::bit(quest_bits, kQuest, 9);
}

// The log (FUN_0058a300).
auto PrisonQuest::log_state(const QuestBits& quest_bits, bool carries_potion) const -> int {
    if (quest::bit(quest_bits, kQuest, 0)) return 0;
    if (quest::bit(quest_bits, kQuest, 1) || quest::bit(quest_bits, kQuest, 13)) {
        if (quest::bit(quest_bits, kQuest, 8)) return quest::bit(quest_bits, kQuest, 9) ? 0xd : 6;
        return 5;
    }
    if (!open) return 0;
    if (carries_potion) return 4;
    if (quest::bit(quest_bits, kQuest, 14)) return 0xc;
    return state < 5 ? log : 0;
}

}  // namespace d2d::rules
