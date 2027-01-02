// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of golden_bird.hpp's functions; their notes are in the header.
#include "golden_bird.hpp"

#include <quest.hpp>

#include <utility>
#include <vector>

namespace d2d::rules {

const std::vector<GoldenBirdQuest::E> GoldenBirdQuest::kBlocks[8] = {
    { { 245, 527, true }, { 252, 528, false } },
    { { 264, 529, true } },
    { { 245, 531, false }, { 254, 534, true }, { 297, 530, false }, { 253, 532, false }, { 252, 533, false } },
    { { 245, 531, true }, { 253, 532, false }, { 252, 533, false } },
    { { 254, 534, false }, { 255, 535, false }, { 253, 536, false }, { 297, 537, false } },
    { { 254, 538, true }, { 264, 539, false }, { 245, 540, false }, { 255, 541, false } },
    { { 254, 538, false }, { 264, 539, false }, { 245, 540, false }, { 255, 541, false }, { 297, 542, false } },
    { { 245, 527, false }, { 252, 528, false } },
};

// LAB_005ba9a0 (-1 for each departing item) and FUN_005ba9e0 (one per code
// the joiner carries). A pickup or Meshif's exchange leaves the count alone.
bool GoldenBirdQuest::carrier_left(bool has_figurine, bool has_bird) {
    if (!has_figurine && !has_bird) return false;
    quest_items -= int(has_figurine) + int(has_bird);
    if (quest_items != 0 || !open || !figurine_dropped || state >= 4) return false;
    item_missing = true;
    log = 6;
    return true;
}

bool GoldenBirdQuest::join_more(bool has_figurine, bool has_bird) {
    if (!has_figurine && !has_bird) return false;
    quest_items += int(has_figurine) + int(has_bird);
    if (quest_items != 1 || !open || !item_missing) return false;
    item_missing = false;
    log = has_bird ? 3 : 1;
    return true;
}

void GoldenBirdQuest::join(const QuestBits& quest_bits, bool has_bird, bool has_figurine) {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) { open = false; due = armed = false; return; }
    if (has_bird) { due = armed = false; state = 3; log = quest::bit(quest_bits, kQuest, 4) ? 4 : 3; return; }
    if (has_figurine) { due = armed = false; state = log = quest::bit(quest_bits, kQuest, 2) ? 2 : 1; }
}

void GoldenBirdQuest::made(int unit_id) {
    if (!open || !due || !armed) return;
    bound = unit_id;
    armed = false;
}

auto GoldenBirdQuest::killed(const QuestBits& quest_bits, int unit_id) -> bool {
    if (!open || !due || unit_id != bound) return false;
    bound = -1;
    if (quest::bit(quest_bits, kQuest, 0)) return false;
    due = false;
    figurine_dropped = true;
    ++quest_items;
    if (state == 0) quest::state_to(state, 1);
    if (log == 0) { log = 1; news = true; }
    return true;
}

auto GoldenBirdQuest::picked_up(QuestBits& quest_bits, bool bird) -> bool {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return false;
    quest::state_to(state, bird ? 3 : 1);
    log = state;
    news = true;
    if (bird || quest::bit(quest_bits, kQuest, 6)) return false;
    quest::set(quest_bits, kQuest, 6);
    return true;
}

auto GoldenBirdQuest::talk(const QuestBits& quest_bits, int npc, bool has_figurine, bool has_bird, int player) const -> std::vector<QuestMsg> {
    int block = -1;
    if (quest::bit(quest_bits, kQuest, 0)) block = rewarded.has(player) ? 6 : -1;
    else if (quest::bit(quest_bits, kQuest, 1)) block = 5;
    else if (has_bird) block = npc == kCain && !quest::bit(quest_bits, kQuest, 4) ? 3 : 2;
    else if (has_figurine) {
        const bool told = quest::bit(quest_bits, kQuest, 2), asks = npc == kCain || npc == kAsheara;
        block = asks ? (told ? 7 : 0) : 1;
    }
    std::vector<QuestMsg> out;
    if (block >= 0)
        for (const auto& entry : kBlocks[block]) if (entry.npc == npc) out.push_back({ entry.string, entry.greet });
    return out;
}

auto GoldenBirdQuest::alert(const QuestBits& quest_bits, int npc, bool has_figurine, bool has_bird) -> bool {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return false;
    if (npc == kAlkor) return has_bird;
    if (npc == kMeshif) return has_figurine;
    if (npc == kCain) return (has_figurine && !quest::bit(quest_bits, kQuest, 2)) || (has_bird && !quest::bit(quest_bits, kQuest, 4));
    return false;
}

auto GoldenBirdQuest::said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string, bool has_figurine, bool has_bird, int player) -> Heard {
    Heard out;
    if (quest::bit(quest_bits, kQuest, 0)) return out;
    if (npc == kCain && string == kCainFigurine) { out.party_bit = 2; quest::set(quest_bits, kQuest, 2); if (state == 1) { quest::state_to(state, 2); cain_told = closing = true; } }
    if (npc == kCain && string == kCainBird) { out.party_bit = 4; quest::set(quest_bits, kQuest, 4); cain_bird = true; }
    if (npc == kMeshif && string == kMeshifSwap && has_figurine) { out.takes_figurine = out.gives_bird = true; quest::state_to(state, 3); meshif_swapped = closing = true; }
    if (npc == kAlkor && string == kAlkorTakes && has_bird && !quest::bit(quest_bits, kQuest, 1)) {
        out.takes_bird = true;
        if (open && state != 4) quest::state_to(state, 4);
        quest::set(quest_bits, kQuest, 1);
        out.party_bit = 1;
        alkor_took = closing = true;
    }
    if (npc == kAlkor && string == kAlkorPotion && quest::bit(quest_bits, kQuest, 1)) {
        quest::set(quest_bits, kQuest, 1, false);
        quest::set(quest_bits, kQuest, 0);
        quest::set(quest_bits, kQuest, 13);
        for (int bit = 2; bit < 12; ++bit) quest::set(quest_bits, kQuest, bit, false);
        quest::set(quest_bits, kQuest, 5);
        if (open) quest::state_to(state, 5);
        out.gives_potion = true; rewarded.add(player);
        quest::set(game_bits, kQuest, 13);
    }
    return out;
}

void GoldenBirdQuest::party_heard(QuestBits& quest_bits, int bit) {
    if (!quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1)) quest::set(quest_bits, kQuest, bit);
}

void GoldenBirdQuest::talk_closed(int npc) {
    if (!closing) return;
    if (npc == kAlkor) { if (std::exchange(alkor_took, false)) { log = 5; news = true; } return; }
    if (npc == kCain) {
        if (std::exchange(cain_told, false)) { log = 2; news = true; }
        if (std::exchange(cain_bird, false)) { log = 4; news = true; }
        return;
    }
    if (npc == kMeshif && std::exchange(meshif_swapped, false)) { log = 3; news = true; }
}

auto GoldenBirdQuest::drink(QuestBits& quest_bits) -> bool {
    if (!quest::bit(quest_bits, kQuest, 5)) return false;
    quest::set(quest_bits, kQuest, 5, false);
    return true;
}

auto GoldenBirdQuest::log_state(const QuestBits& quest_bits, bool has_figurine, bool has_bird, bool single_player) const -> int {
    if (!quest::bit(quest_bits, 0xf, 0)) return 0;
    if (quest::bit(quest_bits, kQuest, 1)) return 5;
    if (quest::bit(quest_bits, kQuest, 0)) return quest::bit(quest_bits, kQuest, 13) ? 0xd : 0xb;
    if (has_bird) return quest::bit(quest_bits, kQuest, 4) ? 4 : 3;
    if (has_figurine) return quest::bit(quest_bits, kQuest, 2) ? 2 : 1;
    if (!open) return 0;
    return log > 5 ? (single_player ? 6 : 7) : log;
}

}  // namespace d2d::rules
