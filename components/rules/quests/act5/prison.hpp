// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act5.md.
#pragma once

#include <act5/shared.hpp>
#include <quest.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <vector>

namespace d2d::rules {

// Prison of Ice (a5q3.cpp, word 0x25, record 0x21, FUN_0058a410). State: 0
// shut, 1 open (a5q2's chain, or the Arreat Plateau), 2 Malah told (20116),
// 3 the Crystalline Passage / Frozen River, or out of Harrogath at 2; 4
// frozen Anya's 20131 (no potion), 5 thawed (OperateFn 67), 6 Nihlathak's
// Temple first. The Frozen River's marker (object 460) makes frozen Anya
// (fana, object 558) 25 frames on (FUN_0058a500); Malah gives the Thawing
// Potion ("ice", 20127); used on her, she thaws (FUN_0058aab0: mode 2, then
// drehyaiced at her spot, the chain). Malah's 20132 then gives the Scroll of
// Resistance ("tr2", bit 8) and sends Anya home (record +0x84: 0 frozen, 1
// thawed, 2 in town); Anya's 20136 a rare class item (bit 9). Both: bit 0.
// Record +0x88: Nihlathak's left town (FUN_005893e0), and the Halls of
// Vaught's marker (462, InitFn 69) has him there. Log: 1 told, 2 she's
// found, 3 no potion, 4 the potion carried, 5 thawed, 6 the scroll, 13
// both rewards.
struct PrisonQuest {
    static constexpr int kQuest = 0x25, kMalah = act5_detail::kMalah, kAnya = act5_detail::kAnya, kFrozen = act5_detail::kFrozenAnya;
    static constexpr int kTold = 20116, kPotion = 20127, kNoPotion = 20131, kScroll = 20132, kAnyaReward = 20136;
    static constexpr int kFana = 558, kRiverMarker = 460, kAnyaMarker = 459, kNihlathakMarker = 462, kNihlathakBoss = 60;   // objects.txt; SuperUniques
    static constexpr int kFanaFrames = 0x19;
    static constexpr const char* kPotionCode = "ice";
    static constexpr const char* kScrollCode = "tr2";
    // Anya's item (0x735f6c normal, 0x735efc nightmare, 0x735f34 hell; by
    // class, the seventh the assassin's): rare, at the player's level.
    static const std::array<std::array<std::vector<const char*>, 7>, 3> kAnyaItems;
    bool open = true;
    int state = 0, log = 0;
    bool told_heard = false;       // data +0xac
    bool potion_heard = false;     // data +0x101
    bool scroll_again = false;     // data +0x102
    int potions = 0;               // data +0xd8: potions out
    int anya = 0;                  // data +0x84
    bool town_left = false;        // data +0x88
    bool fana_made = false;        // data +0xa4
    bool thawing = false;          // data +0x100: the thaw's timer
    int thaw_step = 0;             // data +0x8c
    int thaw_steps = 0;            // quest steps since the thaw's timer last ran
    bool news = false;

    // The player joins.
    void join_more(QuestBits& quest_bits, bool betrayal_open, bool carries_potion);
    void join(const QuestBits& quest_bits, bool carries_potion);
    // a5q2's chain (FUN_00589160).
    void opened() { if (open && state == 0) state = 1; }
    // FUN_005893e0's record part: Nihlathak leaves town.
    void leave_town() { town_left = true; }
    // A level change: the player's own bits, and what every player in the game gets the same way (share).
    struct Entered { int marks = 0; bool shut = false; };   // the state marked with (0 none); Nihlathak's levels shut it
    Entered enter(QuestBits& quest_bits, int from, int into);
    static void share(QuestBits& quest_bits, const Entered& entered);
    // Fana's InitFn (74, FUN_0058aa50): the log 2.
    void fana_seen() { if (open && log < 2) { log = 2; news = true; } }
    // Fana used.
    bool thaw(QuestBits& quest_bits, bool carries_potion);
    // A quest-clock step.
    bool thaw_quest_step();
    // The thaw's timer, a run each: 1 fana's mode 2; 2 she's drehyaiced, the chain on.
    int thaw_tick();
    // The Scroll of Resistance read: only with bit 8 (given) and not bit 7 (read); bit 7 set.
    static bool read_scroll(QuestBits& quest_bits);
    // The scroll's resistances in an expansion game: 10 for each difficulty whose word has bit 7.
    static int scroll_resist(const std::array<QuestBits, 3>& by_difficulty);
    // Malah's talk closes.
    void talk_closed(int npc);
    // Which of kAnyaItems a player of `level` gets from.
    static int anya_item_table(int difficulty, int level, bool single_player);
    // Heard (FUN_00589580): the item to give and its quality / level (the
    // player's), and Anya sent home.
    struct Heard { const char* give = nullptr; bool rare = false, anya_home = false; };
    Heard said(QuestBits& quest_bits, int npc, int string, bool carries_potion, bool carries_scroll, int item_table, int player_class, const auto& roll) {   // roll: drawn only for Anya's item
        Heard out;
        if (npc == kMalah) {
            if (string == kTold) { told_heard = true; quest::state_to(state, 2); act5_detail::mark(quest_bits, kQuest, state); return out; }
            if (string == kPotion) {
                if (carries_potion || potions != 0) return out;
                ++potions; potion_heard = true; out.give = kPotionCode;
                return out;
            }
            if (string == kScroll) {
                if (quest::bit(quest_bits, kQuest, 1) && !quest::bit(quest_bits, kQuest, 0)) {
                    out.give = kScrollCode;
                    quest::set(quest_bits, kQuest, 8);
                    if (!quest::bit(quest_bits, kQuest, 9)) { if (open && log < 6) { log = 6; news = true; } }
                    else { quest::set(quest_bits, kQuest, 1, false); quest::set(quest_bits, kQuest, 0); }
                    if (anya == 1) { anya = 2; out.anya_home = true; }
                    return out;
                }
                if ((quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 15)) && !scroll_again && quest::bit(quest_bits, kQuest, 8)
                    && !quest::bit(quest_bits, kQuest, 7) && !carries_scroll) { scroll_again = true; out.give = kScrollCode; }
                return out;
            }
        } else if (npc == kAnya && string == kAnyaReward) {
            if (!quest::bit(quest_bits, kQuest, 1) || quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 10)) return out;
            const auto& items = kAnyaItems[std::size_t(std::clamp(item_table, 0, 2))][std::size_t(std::clamp(player_class, 0, 6))];
            out.give = items[roll() % items.size()]; out.rare = true;
            quest::set(quest_bits, kQuest, 9);
            if (quest::bit(quest_bits, kQuest, 8)) { quest::set(quest_bits, kQuest, 1, false); quest::set(quest_bits, kQuest, 0); }
            quest::set(quest_bits, kQuest, 10);
            return out;
        }
        if (string == kNoPotion && open) { heard_no_potion(); if (log < 3) { log = 3; news = true; } }
        return out;
    }
    // Blocks (0x734320 by 0x734304; FUN_00589b00).
    static const std::vector<act5_detail::Entry> kBlocks[7];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, bool carries_potion) const;
    // The "!".
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc, bool carries_potion) const;
    // The log.
    [[nodiscard]] int log_state(const QuestBits& quest_bits, bool carries_potion) const;

private:
    // 20131 heard (FUN_00589580's tail): state 4 from under, Nihlathak gone.
    void heard_no_potion() { if (open && state < 4) { quest::state_to(state, 4); leave_town(); } }
};

}  // namespace d2d::rules
