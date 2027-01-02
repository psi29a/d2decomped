// SPDX-License-Identifier: GPL-3.0-or-later
// What every quest shares: the flags a save keeps, the players a record lists
// and the messages an NPC has (docs/research/re/quests.md).
#pragma once

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace d2d::rules {

struct Rng;

// Flavie's chat block (one run of her talk hook): a warning (0, 1) or a
// beware (2..4), on the player's seed. A talk runs the hook twice.
int flavie_block(bool warn, Rng& player_seed);

// A difficulty's quest flags (the d2s block's 96 bytes): quest q's bit b
// is bit q * 16 + b (FUN_0065c310 / 0065c360 / 0065c3a0).
using QuestBits = std::array<std::uint8_t, 96>;

// The original client's quest log has slots 0..40; its flag packet has
// all 48 quest words from the save. Act III already uses log slots 17..22.
inline constexpr std::size_t kQuestLogCount = 41;

inline constexpr std::size_t kQuestFlagCount = QuestBits{}.size() / 2;

using QuestLogStates = std::array<std::uint8_t, kQuestLogCount>;

using QuestGameFlags = std::array<std::uint16_t, kQuestFlagCount>;

// A difficulty's quest words as a game takes them from the save: quests
// 0..41 lose bits 13 and 14 and take bit 15 where bit 1 is set.
void quest_bits_loaded(QuestBits& quest_bits);

// Quest word `quest`'s flag `bit`: tested, set or cleared.
// FUN_00545b80, asked before a warp's trip: whether a quest holds the way from level `from` to `destination`.
struct WarpGates {
    bool tomb_shut = false;     // the Seven Tombs open and the wall before Duriel whole (record 13, data +0xb)
    bool orb_whole = false;     // the Compelling Orb (record 0x13, data +0xc 0)
    bool ancients_up = false;   // the Rite open and the Ancients not beaten (record 0x23)
    bool baal_out = false;      // Baal not gone in (record 0x24, data +0x86 not 1)
};

[[nodiscard]] bool quest_blocks_warp(int from, int destination, const WarpGates& gates);

namespace quest {
inline constexpr int kDoneWatched = 12, kWatchable = 0x2a;   // the log's done animation has played; the quests it's kept for
[[nodiscard]] bool bit(const QuestBits& quest_bits, int quest, int bit);
void set(QuestBits& quest_bits, int quest, int bit, bool set = true);
// A record's state (+0xc) moves to `value`, kept as the record's unsigned byte (FUN_00544350; its
// "changing state to %d" chat needs 0x8846dc, which nothing writes). tools/emu/quest_state.py.
constexpr void state_to(int& state, int value) { state = int(std::uint8_t(value)); }
// A record's list of players by unit id: up to 32 ids, the count at +0x80.
// A full list takes no more; a dropped id's place takes the last one's.
struct Players {
    static constexpr int kMax = 32;
    std::array<int, kMax> ids{};
    int count = 0;
    [[nodiscard]] bool has(int player) const { return std::ranges::contains(ids.begin(), ids.begin() + count, player); }
    void add(int player);
    void remove(int player);
    void clear() { count = 0; }
};
// Many quests' leave hook (FUN_00545530): the leaver out of `rewarded` (the
// record's +0x1c) only when their word `quest` has bits 1 and 0 both set.
void left_rewarded(Players& rewarded, const QuestBits& quest_bits, int quest, int player);
}  // namespace quest

// Akara's reset of the stat and skill points (the Den of Evil's reward):
// its flags are quest 41's (0 used, 1 open, 13 opened late).
inline constexpr int kRespecQuest = 41;

// A quest message an NPC has for the player (FUN_00543790): its string.tbl
// id; `greet` plays as the NPC is clicked (kind 0), else it's a talk topic
// (kind 2) under the quest's name.
struct QuestMsg { int string = 0; bool greet = false; };

// An NPC's lines as the client takes them, whatever quest each is of: by string id (FUN_006616e0), so the lowest greeting
// is the one spoken.
void sort_messages(std::vector<QuestMsg>& messages);

// The quest log's state the server sends a player for a quest whose record has no log function of its own.
[[nodiscard]] int quest_log(const QuestBits& quest_bits, int quest, int state, int log, int done);

}  // namespace d2d::rules
