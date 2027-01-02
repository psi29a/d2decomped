// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of cain.hpp's functions; their notes are in the header.
#include "cain.hpp"

#include <level_ids.hpp>
#include <quest.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace d2d::rules {

const std::vector<CainQuest::E> CainQuest::kBlocks[10] = {
    { { kAkara, 97, true } },
    { { kAkara, 99, false }, { 150, 98, false }, { 154, 100, false }, { 147, 102, false }, { 155, 101, false } },
    { { 150, 105, false }, { 155, 107, false }, { 154, 103, false }, { kAkara, 104, false }, { 147, 106, false } },
    { { 150, 108, false }, { 155, 111, false }, { 154, 109, false }, { kAkara, 112, true }, { 147, 110, false } },
    { { 150, 113, false }, { 155, 116, false }, { 154, 114, false }, { kAkara, 117, false }, { 147, 115, false } },
    { { 150, 119, false }, { 155, 122, false }, { 154, 121, false }, { kCampCain, 123, true }, { kAkara, 118, true }, { 147, 120, false } },
    { { kCampCain, 125, true } },
    { { kCampCain, 123, false }, { kAkara, 118, false }, { 147, 120, false } },
    { { kCampCain, 125, false } },
    { { kCain, 124, true } },
};

// The chain reached it (+0xf0, FUN_00593d70, from quest 2's): state
// 0 → 1. True: it passes on to quest 3's (+0x10).
auto CainQuest::open() -> bool {
    if (state == 0 && active) { quest::state_to(state, 1); return false; }
    return state == 6 || !active;
}

// A later player's +0xd8 (FUN_00592b90) only adds each scroll they carry
// to +0x7c, which the rewind left out above alone reads.
// The player joins, carrying the scroll (bks) / the deciphered one (bkd) (FUN_00597030).
auto CainQuest::join(const QuestBits& quest_bits, bool bks, bool bkd) -> void {
    active = !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 15);
    if (!active) {
        camp_due = true;
        if (quest::bit(quest_bits, kQuest, 0)) rescued_flag = true;
        else closed_join = true;
        rejoined = stones_open = true;
    } else if (quest::bit(quest_bits, kQuest, 4)) {
        log = 4; state = 5;
        rejoined = deciphered = stones_open = tree_used = true;
    } else if (quest::bit(quest_bits, kQuest, 3)) { state = 3; log = 1; }
    else if (quest::bit(quest_bits, kQuest, 2)) { state = 2; log = 1; }
    if (bkd) { state = 5; log = 3; deciphered = tree_used = true; }
    else if (bks) { state = 4; log = 2; tree_used = true; }
}

auto CainQuest::talk(const QuestBits& quest_bits, int npc, bool bks, int player) const -> std::vector<QuestMsg> {
    const bool bit0 = quest::bit(quest_bits, kQuest, 0), bit1 = quest::bit(quest_bits, kQuest, 1), b13 = quest::bit(quest_bits, kQuest, 13), b14 = quest::bit(quest_bits, kQuest, 14);
    int block = -1;
    if (npc == kCampCain && !thanked.has(player) && b13) block = 5;
    else if (bit1) block = npc == kCampCain && thanked.has(player) ? 7 : 5;
    else if (missed.has(player)) block = 6;
    else if (rewarded.has(player)) block = npc == kCampCain && !thanked.has(player) ? 5 : b14 ? 8 : bit0 ? 7 : -1;
    else if (!b14 && state != 0 && !bit0 && !quest::bit(quest_bits, kQuest, 15)) block = bks ? 3 : state == 4 ? 2 : state <= 5 ? state - 1 : -1;
    if (npc == kCain) block = 9;
    std::vector<QuestMsg> out;
    if (block >= 0)
        for (const auto& entry : kBlocks[block]) if (entry.npc == npc) out.push_back({ entry.string, entry.greet });
    return out;
}

// The balloon over `npc` (FUN_00592fb0).
auto CainQuest::alert(const QuestBits& quest_bits, int npc, bool bks, int player) const -> bool {
    const bool bit0 = quest::bit(quest_bits, kQuest, 0), bit1 = quest::bit(quest_bits, kQuest, 1), b13 = quest::bit(quest_bits, kQuest, 13);
    if (npc == kAkara) return (state == 4 && !bit0 && !bit1 && bks) || (state == 1 && !bit0 && !bit1) || (state == 6 && b13 && !bit0) || bit1;
    return npc == kCampCain && (missed.has(player) || (!thanked.has(player) && b13));
}

auto CainQuest::said(QuestBits& quest_bits, int npc, int string, bool bks, int player) -> Said {
    if (npc == kCampCain) {
        if (string == 125) { rewarded.add(player); missed.remove(player); }
        if (string == 126 || string == 123) thanked.add(player);
        return Said::none;
    }
    if (npc != kAkara) return Said::none;
    if (string == 97) { akara_log = true; quest::state_to(state, 2); return Said::none; }
    if (string == 112 && bks) {
        decipher_log = deciphered = true;
        quest::state_to(state, 5); log = 3;
        return Said::decipher;
    }
    if (string != 118 || !quest::bit(quest_bits, kQuest, 1)) return Said::none;
    quest::set(quest_bits, kQuest, 0);
    quest::set(quest_bits, kQuest, 1, false);
    rewarded.add(player);
    if (quest::bit(quest_bits, kQuest, 13)) {
        log = 0xd; quest::state_to(state, 6);
        rescued_flag = true;
    }
    if (closed_join) rescued_flag = true;
    return Said::ring;
}

// The talk with `npc` closed (FUN_005921b0): Tristram Cain's sets +0x93.
auto CainQuest::talk_closed(QuestBits& quest_bits, int npc) -> bool {
    if (npc == kCain) tristram_talked = true;
    if (npc != kAkara) return false;
    const bool marks = akara_log || decipher_log;        // 0x5921fe, 0x592230
    if (akara_log) { log = 1; akara_log = false; news = true; mark(quest_bits); }      // flag 1 (0x5921e9)
    if (decipher_log) { log = 3; mark(quest_bits); decipher_log = false; news = true; }   // flag 1 (0x59221f)
    return marks;
}

// The player went from level `from` to `dest` (FUN_00596de0). True:
// camp Cain's due in the camp (FUN_00592960).
auto CainQuest::enter(QuestBits& quest_bits, int from, int dest, int player) -> bool {
    if (dest == kTristram && !camp_cain && !resolved && state > 5) { quest::state_to(state, 5); log = 4; mark(quest_bits); }
    const bool fresh = !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1);
    if (from == level_ids::kRogueEncampment) {
        rewarded.remove(player); missed.remove(player);
        if (fresh && state == 2) quest::state_to(state, 3);          // the player's bit waits for item_event (0x596eef)
    }
    if (dest == level_ids::kRogueEncampment) return camp_spawn();
    if (dest == level_ids::kLutGholein && fresh && !resolved && state < 6) { rogues(quest_bits, player); tree_used = true; }
    return false;
}

// The Tree of Inifuss (OperateFn 12, FUN_00593af0). True: the scroll
// (bks) drops at the tree.
auto CainQuest::tree(const QuestBits& quest_bits, bool has_scroll) -> bool {
    if (!active || state >= 6 || tree_used || quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1) || has_scroll) return false;
    quest::state_to(state, 4); log = 2; news = true;                     // flag 1 (0x593c3d)
    tree_used = true;
    return true;
}

// The stones' order from the quest rng (game+0x10f4 +0x18, drawn on in
// place; FUN_00592e90): seed = low * 0x6ac690c5 + high; step n goes to
// slot low % 5 if it's free.
auto CainQuest::stone_order(std::uint32_t& low, std::uint32_t& high) -> void {
    order = {};
    for (int step = 0; step < 5;) {
        const std::uint64_t seed = std::uint64_t(low) * 0x6ac690c5u + high;
        low = std::uint32_t(seed); high = std::uint32_t(seed >> 32);
        if (!order[low % 5]) order[low % 5] = 17 + step++;
    }
    ordered = true;
}

// A Cairn Stone touched (OperateFn 9, FUN_00593710): the fifth sends log 4 (flag 1).
auto CainQuest::stone(QuestBits& quest_bits, int stone, bool bkd, bool fresh) -> Stone {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return Stone::none;
    if (!bkd) { ++throttle; return Stone::none; }
    if (!active || state > 5 || stones_done) return Stone::none;
    state = 5;
    if (stone != order[std::size_t(touched)]) return Stone::none;   // out of order: ignored, kept
    ++touched;
    if (!fresh) return Stone::none;
    if (touched < 5) return Stone::lit;
    stones_done = true;
    if (log < 4) { log = 4; news = true; quest::set(quest_bits, kQuest, 4); }   // flag 1 (0x593a65)
    return Stone::portal;
}

// The stones as Stony Field comes up (InitFn 6, FUN_005935e0). True:
// the portal's re-made at StoneAlpha (FUN_00592d50: x + 4, y + 4).
auto CainQuest::stones_init() -> bool {
    if (active && !rejoined) return false;
    rejoined = false;
    if (portal_made) return false;
    return portal_made = true;
}

// The Gibbet (OperateFn 10, FUN_00593480), `fresh` its mode 0. True: it
// opens, the player took part (bits 13, 1).
auto CainQuest::gibbet(QuestBits& quest_bits, bool fresh) -> bool {
    if (!active || resolved || state >= 6) return false;
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1) || !fresh) return false;
    quest::set(quest_bits, kQuest, 13); quest::set(quest_bits, kQuest, 1);
    return true;
}

// The Gibbet's opened (its mode end, FUN_00593290): Tristram Cain
// (monster 0x92) comes out at x + 3, y + 3 and walks to his own portal
// (World::cain_walk). `spawned` false (no room for him): a town portal's
// due by it (x + 6, y + 6) and he goes straight to the camp (+0x52).
auto CainQuest::rescued(bool spawned) -> void {
    if (!spawned && !camp_cain) camp_due = true;
    log = 6; news = true;                                // flag 1 (0x593446)
}

// Cain's portal in Tristram (object 189: InitFn 61 FUN_00594290 mode 1,
// its event 7 FUN_005942c0 every 25 frames from its opening): 1 -> 2,
// 2 -> 3 at the first event once Cain's in (+0x91), 3 -> 4 the next.
// The frame, from its opening, it reaches mode 4, Cain in at `entered`.
auto CainQuest::portal_closed_frame(int entered) -> int {
    constexpr int kStep = 25;
    return std::max(2 * kStep, (entered / kStep + 1) * kStep) + kStep;
}

// The portal's mode at `frame` from its opening, mode 4 at `closed`
// (portal_closed_frame; 0 not due): 1 (OP) till the first event 7, 2
// (ON), 3 (S1, the closing loop) the 25 frames before mode 4, then 4
// (S2, one frame held for good: nothing removes it).
auto CainQuest::portal_mode(int frame, int closed) -> int {
    constexpr int kStep = 25;
    if (closed > 0 && frame >= closed) return 4;
    if (closed > 0 && frame >= closed - kStep) return 3;
    return frame < kStep ? 1 : 2;
}

auto CainQuest::cow_king_slain(QuestBits& quest_bits, bool expansion) -> bool {
    if (quest::bit(quest_bits, kQuest, kCowKingBit) || !quest::bit(quest_bits, expansion ? 0x28 : 0x1a, 0)) return false;
    quest::set(quest_bits, kQuest, kCowKingBit);
    return true;
}

// The Cube's Cow Portal (output kind 1, FUN_00594140): none opened this
// game yet (record 0xb's flag, FUN_00544760), the Cow King alive (bit
// 10), the last act's boss down in this difficulty (expansion: quest
// 0x28 bit 0, else 0x1a bit 0), in the Rogue Encampment. Then object 60
// to the Moo Moo Farm by the player (FUN_00545340, FUN_0056d130) and the
// flag set (FUN_00544720); else the inputs stay. The Pandemonium and
// Finale portals (kinds 2 / 3: FUN_00594270 / FUN_00594280) are a bare
// `return 0` in 1.14d, so their keys and organs stay too.
auto CainQuest::cow_portal_opens(const QuestBits& quest_bits, bool opened, bool expansion, int level_id) -> bool {
    return !opened && !quest::bit(quest_bits, kQuest, kCowKingBit) && quest::bit(quest_bits, expansion ? 0x28 : 0x1a, 0) && level_id == level_ids::kRogueEncampment;
}

void CainQuest::mark(QuestBits& quest_bits) const {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return;
    if (state == 2) quest::set(quest_bits, kQuest, 2);
    else if (state > 2 && state < 6) quest::set(quest_bits, kQuest, 3);
}

void CainQuest::rogues(QuestBits& quest_bits, int player) {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1) || resolved || state >= 6) return;
    resolved = true;
    if (!camp_cain) camp_due = true;
    quest::state_to(state, 7); log = 5; news = true;   // flag 1 (FUN_00596de0 0x596ff6, FUN_00597310 0x5973c4)
    rescued_flag = true;
    missed_it(quest_bits, player);
}

void CainQuest::missed_it(QuestBits& quest_bits, int player) {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return;
    quest::set(quest_bits, kQuest, 14);
    missed.add(player);
}

auto CainQuest::note_spot(int x, int y) -> bool {
    if (spot_noted) { portal_entered(); return false; }
    spot_noted = true; spot_x = x; spot_y = y;
    return true;
}

}  // namespace d2d::rules
