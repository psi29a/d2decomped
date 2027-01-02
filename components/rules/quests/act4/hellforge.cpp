// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of hellforge.hpp's functions; their notes are in the header.
#include "hellforge.hpp"

#include <act4/shared.hpp>
#include <quest.hpp>

#include <vector>

namespace d2d::rules {

// A later player's +0xd8 (LAB_005b64c0) counts the hammers about (data
// +0x10), which d2d doesn't keep (the forge asks the hand).
// The player joins (FUN_005b64e0).
auto HellforgeQuest::join(const QuestBits& quest_bits, bool stone) -> void {
    open = !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 15);
    if (!open) return;
    if (!stone) { state = 1; return; }
    if (quest::bit(quest_bits, kQuest, 5)) { stone_given = true; log = 4; state = 2; }
    else if (quest::bit(quest_bits, kQuest, 3)) { log = 1; state = 3; }
    else if (quest::bit(quest_bits, kQuest, 2)) { log = 1; state = 2; }
}

// The Hellforge Hammer into an inventory (LAB_005b5a90, event 4 on an
// item bound to this record: hfh's Items.txt quest 25; the soulstone's
// 23 is a4q1's): 0 → 1 unless done, in this game (13), due, or the log
// at 13. tools/emu/quest_item_events.py.
auto HellforgeQuest::hammer_picked(const QuestBits& quest_bits) -> void {
    if (!quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 13) && !quest::bit(quest_bits, kQuest, 1) && open && log != 13 && state == 0) quest::state_to(state, 1);
}

// The fortress entered (FUN_005b6080).
auto HellforgeQuest::enter(const QuestBits& quest_bits, int into) -> void {
    if (into == act4_detail::kFortress && state == 2 && !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1)) quest::state_to(state, 3);
}

// Heard (FUN_005b6100).
auto HellforgeQuest::said(QuestBits& quest_bits, int npc, int string, int player) -> Heard {
    Heard out;
    if (npc != kCain) return out;
    if (string == kTold) { quest::state_to(state, 2); heard = true; }
    if (string == kGivesStone) { out.gives_stone = true; stone_given = heard = true; if (state < 2) quest::state_to(state, 2); }
    if (string == kReward && quest::bit(quest_bits, kQuest, 1)) {
        if (quest::bit(quest_bits, kQuest, 13) && state != 5) { quest::state_to(state, 5); log = 13; out.chain = true; }
        quest::set(quest_bits, kQuest, 0); quest::set(quest_bits, kQuest, 1, false);
        rewarded.add(player);
    }
    return out;
}

// The Hellforge used (FUN_005b5c10). At mode 0 without the soulstone the player says they can't
// (FUN_00553380) and an open record still at 0 moves to 1 (0x5b5eac), Cain's "!" with it.
auto HellforgeQuest::operate(QuestBits& quest_bits, bool stone, bool hammer_in_hand) -> Struck {
    Struck out;
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return out;
    if (forge_mode == 0 && stone) { forge_mode = 2; log = 3; news = true; out.takes_stone = true; return out; }
    if (forge_mode == 0) { if (open && state == 0) quest::state_to(state, 1); return out; }
    if (forge_mode != 2 || !hammer_in_hand || ++blows < kBlows) return out;
    forge_mode = 3; quest::state_to(state, 4); log = 13; news = true;
    quest::set(quest_bits, kQuest, 13); quest::set(quest_bits, kQuest, 1);
    act4_detail::clear_steps(quest_bits, kQuest);
    out.takes_hammer = out.done = true;
    return out;
}

// Blocks (0x73e140; FUN_005b62d0).
auto HellforgeQuest::talk(const QuestBits& quest_bits, int npc, bool stone, int player) const -> std::vector<QuestMsg> {
    if (npc != kCain) return {};
    if (quest::bit(quest_bits, kQuest, 1)) return { { kReward, true } };
    if (rewarded.has(player)) return { { kReward, false } };
    if (state == 0 || quest::bit(quest_bits, kQuest, 0) || (state > 3 && !quest::bit(quest_bits, kQuest, 13)) || !open) return {};
    if (state == 1) {
        if (stone) return { { kTold, true } };
        if (stone_given || log > 2) return {};
        return { { kGivesStone, true } };
    }
    if (stone || log > 2 || stone_given) return {};
    return { { kGivesStone, true } };
}

// The "!" (FUN_005b5ee0).
auto HellforgeQuest::alert(const QuestBits& quest_bits, int npc) const -> bool {
    return npc == kCain && !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1) && open && state == 1 && !stone_given;
}

}  // namespace d2d::rules
