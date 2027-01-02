// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests.md.
#pragma once

#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <quest.hpp>

#include <array>
#include <cstdint>
#include <vector>

namespace d2d::rules {

// Quest 4; bits: 0 done, 1 reward due, 2 Akara told, 3 under way, 4 the
// stones done, 10 the Cow King dead, 13 took part in the rescue, 14 missed
// it, 15 closed. Fields are the record's data (rec+0x18) bytes.
// Left out: the party's bits (stage B of docs/PONYTAIL_PLAN.md group 4),
// the voices and the quest-item-gone rewind (+0xc4, FUN_00592c80: d2d's
// scrolls only go by the quest); the missed rescue marks the player
// arriving in Lut Gholein, where FUN_00592b10 marks every player.
struct CainQuest {
    static constexpr int kQuest = 4, kAkara = monster_ids::kAkara, kCain = monster_ids::kCain, kCampCain = monster_ids::kCampCain, kStony = level_ids::kStonyField, kTristram = level_ids::kTristram;
    int state = 0;      // +0xc: 0 init, 1 open, 2 Akara told, 3 out of town, 4 scroll, 5 deciphered / stones, 6 done, 7 the Rogues got him
    int log = 0;        // +0xb
    bool active = true; // rec+9: closed at join by bit 0 or 15 (FUN_00544410)
    std::array<int, 5> order{};  // +0x00: the stone (objects.txt Id 17..21) to touch at step i
    int touched = 0;    // +0x0c
    int throttle = 0;   // +0x2c: the "need the scroll" voice's
    bool ordered = false, rejoined = false, stones_open = false, deciphered = false, stones_done = false;   // +0x4a, +0x4c, +0x4d, +0x4e, +0x4f
    bool resolved = false, camp_cain = false, camp_due = false, akara_log = false, closed_join = false;    // +0x50, +0x51, +0x52, +0x53, +0x63
    bool decipher_log = false, portal_made = false, tree_used = false;                                     // +0x64, +0x45, +0x58
    bool rescued_flag = false;  // the game's flag (4, 13): Cain rescued game-wide
    bool spot_noted = false;    // +0x67: Cain's AI noted the spot (FUN_005944b0)
    bool tristram_talked = false;   // +0x93: a talk with Tristram Cain closed; no new talker joins him (FUN_00594610)
    int spot_x = 0, spot_y = 0; // +0x9c / +0xa0: it, in subtiles (FUN_005943b0 moves it on 3 and 3 when no room holds it)
    bool news = false;          // the log sent to each player (FUN_00544300 flag 1, FUN_005920d0) since the World last took it
    quest::Players missed, thanked;   // lists A (+0xb4: missed the rescue) and B (+0x138: heard Cain's thanks)
    quest::Players rewarded;          // rec+0x1c

    // The chain reached it: state 0 → 1.
    bool open();
    // The quest log's state (+0xd 6).
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const { return quest_log(quest_bits, kQuest, state, log, 6); }
    // A player's bits for the state (LAB_00592130).
    void mark(QuestBits& quest_bits) const;
    void join(const QuestBits& quest_bits, bool bks, bool bkd);
    // What `npc` says about it (FUN_00592580): blocks at 0x737668, by the
    // state (0x737648: -1, 0, 1, 2, 3, 4). Once the stones are done
    // (+0x4f) it first takes one bkd a player still carries
    // (FUN_00544160, +0x7c less one): World::act1_talk. Event 0 runs only
    // the talker's act's quests (FUN_00543d10 -> FUN_005438e0's act filter).
    struct E { int npc, string; bool greet; };
    static const std::vector<E> kBlocks[10];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, bool bks, int player) const;
    // The balloon over `npc`.
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc, bool bks, int player) const;
    // The player heard `string` from `npc` (FUN_00592250). decipher: Akara
    // takes the scroll (bks) for the deciphered one (bkd, FUN_005466b0 ilvl
    // 0, quality 2); ring: her reward, a ring (Normal ilvl 7 magic,
    // Nightmare 30 / Hell 60 rare). With bit 13, the game's flag (4, 13)
    // going on runs the chain (+0xf0).
    enum class Said { none, decipher, ring };
    Said said(QuestBits& quest_bits, int npc, int string, bool bks, int player);
    // The talk with `npc` closed. True: every player in the game is marked.
    bool talk_closed(QuestBits& quest_bits, int npc);
    // A Bark Scroll (bks / bkd, Items.txt quest 5: bound to this record)
    // into the player's inventory (event 4, FUN_00592e20): with +9, their
    // bits for the state (LAB_00592130). tools/emu/quest_item_events.py.
    void item_event(QuestBits& quest_bits) const { if (active) mark(quest_bits); }
    // The player went from level `from` to `dest`.
    bool enter(QuestBits& quest_bits, int from, int dest, int player);
    // Camp Cain's due (+0x52 set, +0x51 clear): FUN_005940e0 / FUN_00596de0 then try FUN_00592960.
    [[nodiscard]] bool camp_spawn() const { return camp_due && !camp_cain; }
    // FUN_00592960 found him a spot: he's come (+0x51 1, +0x52 0). With none he stays due.
    void camp_made() { camp_cain = true; camp_due = false; }
    // Not rescued before Act 2: the Rogues get him (FUN_00597310; the Lut
    // Gholein arrival's the same, with the tree's mode). FUN_00596ca0(0, 1)
    // resolves it; the players still in it missed it (FUN_00592b10).
    void rogues(QuestBits& quest_bits, int player);
    // FUN_00592b10's pass: a player neither done nor due missed the rescue.
    void missed_it(QuestBits& quest_bits, int player);
    // The Tree of Inifuss.
    bool tree(const QuestBits& quest_bits, bool has_scroll);
    void stone_order(std::uint32_t& low, std::uint32_t& high);
    // A Cairn Stone (objects.txt Id `stone`, OperateFn 9, FUN_00593710);
    // `fresh`: it's still mode 0. lit: it lights; portal: the fifth — the
    // bkd goes, CairnStones (missile 0x120) opens the way to Tristram.
    enum class Stone { none, lit, portal };
    Stone stone(QuestBits& quest_bits, int stone, bool bkd, bool fresh);
    // The stones as Stony Field comes up.
    bool stones_init();
    // The Gibbet, `fresh` its mode 0.
    bool gibbet(QuestBits& quest_bits, bool fresh);
    // The Gibbet's opened: Tristram Cain comes out at x + 3, y + 3 and walks to his own portal
    // (World::cain_walk).
    void rescued(bool spawned);
    // Tristram Cain went through his portal (FUN_005944f0: +0x91, +0x52):
    // camp Cain's due (FUN_005940e0 → FUN_00592960).
    void portal_entered() { camp_due = true; }
    // Cain's AI's first think (FUN_005e77a0 -> FUN_005944b0): the spot he stands at is noted once for the
    // record (+0x9c / +0xa0, flag +0x67): true then. False when it is noted already: the think takes
    // FUN_005944f0 instead (portal_entered), and the spot stays the one noted.
    bool note_spot(int x, int y);
    // Cain's portal in Tristram (object 189.
    static int portal_closed_frame(int entered);
    // The portal's mode at `frame` from its opening, mode 4 at `closed` (portal_closed_frame.
    [[nodiscard]] static int portal_mode(int frame, int closed);
    // The Cube's Cow Portal.
    static constexpr int kCowKing = 0x27, kCowKingBit = 10;   // his SuperUniques row; the killer's bit
    // His killer's part (FUN_00593e70): false with the bit already or the last act of theirs not won.
    static bool cow_king_slain(QuestBits& quest_bits, bool expansion);
    [[nodiscard]] static bool cow_portal_opens(const QuestBits& quest_bits, bool opened, bool expansion, int level_id);
};

}  // namespace d2d::rules
