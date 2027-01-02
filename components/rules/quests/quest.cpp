// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of quest.hpp's functions; their notes are in the header.
#include "quest.hpp"

#include <level_ids.hpp>
#include <rules.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace d2d::rules {

// FUN_00596a90 (the talk hook +0xa0 FUN_00596c40 puts on quest records 7
// and 25): with the Den's game bit 13 clear, its record open and none of
// the player's quest 1 bits 0, 13, 1, block Range(2) (FUN_0045c390 on the
// player's seed +0x20, 0x596b23); otherwise block Step % 3 + 2, inline on
// the same seed (0x596b48). tools/emu/flavie_talk.py.
int flavie_block(bool warn, Rng& player_seed) { return warn ? player_seed(2) : 2 + int(player_seed.next() % 3); }

bool quest_blocks_warp(int from, int destination, const WarpGates& gates) {
    switch (destination) {
    case level_ids::kDurielsLair: return gates.tomb_shut;                                          // FUN_0059db20
    case level_ids::kDuranceOfHateLevel1: return gates.orb_whole && from != level_ids::kDuranceOfHateLevel1 + 1;   // FUN_005bbfa0
    case level_ids::kAncientsWay:
    case level_ids::kWorldstoneKeepLevel1: return from == level_ids::kArreatSummit && gates.ancients_up;   // FUN_0058d090
    case level_ids::kWorldstoneChamber: return gates.baal_out;                                     // FUN_0058e640
    default: return false;
    }
}

// The save loader (FUN_00532be0, after "Woo!" version 6) copies each
// difficulty's 96 bytes with FUN_0065c4d0(dst, src, 0x60, 1): for bit k =
// 14, 30, .. while k < 0x2ae (quest words 0..41) it clears bits k - 1 and k
// (13, 14) and sets k + 1 (15) when bit k - 13 (1) is set. tools/emu/quest_load.py.
void quest_bits_loaded(QuestBits& quest_bits) {
    for (int word = 0; 14 + 16 * word < 0x2ae; ++word) {
        quest::set(quest_bits, word, 13, false);
        quest::set(quest_bits, word, 14, false);
        if (quest::bit(quest_bits, word, 1)) quest::set(quest_bits, word, 15);
    }
}

namespace quest {

bool bit(const QuestBits& quest_bits, int quest, int bit) {   // 0x410b30
    const int bit_index = quest * 16 + bit;
    return quest_bits[std::size_t(bit_index >> 3)] >> (bit_index & 7) & 1;
}

void set(QuestBits& quest_bits, int quest, int bit, bool set) {   // 0x410b10, 0x410b50
    const int bit_index = quest * 16 + bit;
    const auto mask = std::uint8_t(1u << (bit_index & 7));
    auto& byte = quest_bits[std::size_t(bit_index >> 3)];
    byte = std::uint8_t(set ? byte | mask : byte & ~mask);
}

// A record's player list (act1-end.md: 32 u32 ids, a u16 count at +0x80),
// ECX the list and EDX the id. FUN_00545200 adds only below 32 (`cmp si,
// 0x20` at 0x545208) and skips an id already there; FUN_00545240 copies the
// last id into the dropped one's place (0x54526f) and answers 1, 0 when it
// isn't there. FUN_00545290 and FUN_005452c0 (the record's +0x1c list,
// count at +0x9c) are `has`, FUN_00545300 `clear`. tools/emu/quest_players.py.
void Players::add(int player) {
    if (count >= kMax || has(player)) return;
    ids[std::size_t(count)] = player;
    ++count;
}

void Players::remove(int player) {
    for (int index = 0; index < count; ++index) {
        if (ids[std::size_t(index)] != player) continue;
        ids[std::size_t(index)] = ids[std::size_t(count - 1)];
        --count;
        return;
    }
}

// FUN_00545530: FUN_0065c310 answers 0 or 1, so its `== 1` on bit 1 and
// `!= 0` on bit 0 mean both set; an empty list (+0x9c 0) is skipped, where
// remove does nothing anyway. tools/emu/quest_packets.py runs it.
void left_rewarded(Players& rewarded, const QuestBits& quest_bits, int quest, int player) {
    if (bit(quest_bits, quest, 1) && bit(quest_bits, quest, 0)) rewarded.remove(player);
}

}

}

namespace d2d::rules {

// The quest log's state the server sends a player for a quest whose record
// has no log function of its own (+0xe8 0, FUN_00543f90): `done` is the
// record's +0xd, the state it's over from; 12 reads "another player's".
int quest_log(const QuestBits& quest_bits, int quest, int state, int log, int done) {
    const bool b13 = quest::bit(quest_bits, quest, 13), b14 = quest::bit(quest_bits, quest, 14);
    if (state < done) return b14 || (quest == 4 && log == 6 && !b13) ? 12 : log;
    if (b13) return log;
    if (quest == 4 && b14) return state == 6 ? 12 : log;
    return quest == 11 && log == 4 ? 4 : 12;
}

// FUN_006616e0, an insertion sort (FUN_006615f0) on LAB_006615d0.
// 0x6612f0: a message put in the list.
void sort_messages(std::vector<QuestMsg>& messages) { std::ranges::stable_sort(messages, {}, &QuestMsg::string); }

}  // namespace d2d::rules
