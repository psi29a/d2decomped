// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of horadric_staff.hpp's functions; their notes are in the header.
#include "horadric_staff.hpp"

#include <quest.hpp>

#include <cstddef>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::rules {

// A later player's +0xd8 (FUN_0059e970) counts the parts they carry and,
// with data +0x2b set (not traced), resets the Tombs' data +0x10 when its
// +0xe isn't 1. It counts the staff too (+0x1c), which no log reads.
auto HoradricStaffQuest::count(const Items& items) -> void {
    shafts += int(items.shaft);
    amulets += int(items.amulet);
    cubes += int(items.cube);
}

// The chests count what they drop (FUN_00599cf0, FUN_00599df0), the altar
// its amulets (FUN_0059a7e0); the scroll isn't counted (FUN_00599c10).
auto HoradricStaffQuest::dropped(std::string_view code) -> void {
    shafts += int(code == "msf");
    amulets += int(code == "vip");
    cubes += int(code == "box");
}

// The staff made (FUN_0059e5c0): one shaft and one amulet fewer.
auto HoradricStaffQuest::made() -> void {
    staff_made = true;
    --shafts;
    --amulets;
}

// The player joins (FUN_0059e850): parts no longer carried are no
// longer shown, unless all three are, the staff's made or placed.
auto HoradricStaffQuest::join(QuestBits& quest_bits, const Items& items, bool staff_placed) -> void {
    count(items);
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 15)) open = false;
    if (quest::bit(quest_bits, kQuest, 0) || staff_placed || items.staff || (items.shaft && items.cube && items.amulet)) return;
    if (!items.shaft) quest::set(quest_bits, kQuest, 5, false);
    if (!items.cube) quest::set(quest_bits, kQuest, 6, false);
    if (!items.amulet) quest::set(quest_bits, kQuest, 4, false);
}

auto HoradricStaffQuest::talk(const QuestBits& quest_bits, int npc, const Items& items, int player) const -> std::vector<QuestMsg> {
    if (npc != kCain) return {};
    int block = 4;
    if (!quest::bit(quest_bits, kQuest, 1)) {
        const auto found = pick(quest_bits, items);
        if (found.news && found.block >= 0) block = found.block;
        else if (rewarded.has(player)) block = 5;
        else if (quest::bit(quest_bits, kQuest, 0)) return {};
        else if (found.block < 0) { if (!quest::bit(quest_bits, kQuest, 3)) return {}; block = 6; }
        else block = found.block;
    }
    return { { kLines[std::size_t(block)], block < 5 } };
}

// Cain's "!" (FUN_005996c0): the reward due, or a part to show.
auto HoradricStaffQuest::alert(const QuestBits& quest_bits, int npc, const Items& items) -> bool {
    return npc == kCain && (quest::bit(quest_bits, kQuest, 1) || pick(quest_bits, items).news);
}

// The player heard `string` from Cain (FUN_005997f0). True: he read the
// scroll, which goes (FUN_00544160 -> FUN_005440a0).
auto HoradricStaffQuest::said(QuestBits& quest_bits, int npc, int string, int player) -> bool {
    if (npc != kCain) return false;
    switch (string) {
    case 335: quest::set(quest_bits, kQuest, 3); return true;
    case 336: quest::set(quest_bits, kQuest, 4); break;
    case 337: quest::set(quest_bits, kQuest, 5); break;
    case 338: quest::set(quest_bits, kQuest, 6); break;
    case 339:
        quest::set(quest_bits, kQuest, 1, false);
        rewarded.add(player);
        for (const int bit : { 10, 4, 6, 5 }) quest::set(quest_bits, kQuest, bit);
        break;
    default: return false;
    }
    quest::set(quest_bits, kQuest, 3);
    return false;
}

// The log (+0xe8, FUN_0059e630): nothing till Act 1's over; the parts
// as carried and shown; 9 when the record's count of one is zero (the Cube
// or shaft once its chest dropped, the amulet once the altar's used); once
// done 5 / 6 till the Seven Tombs, then 11 / 13.
auto HoradricStaffQuest::log_state(const QuestBits& quest_bits, const Items& items, bool altar_used) const -> int {
    auto bit = [&](int index) { return quest::bit(quest_bits, kQuest, index); };
    if (!quest::bit(quest_bits, 7, 0)) return 0;
    if (bit(0) || bit(1)) return !quest::bit(quest_bits, 14, 0) ? (bit(10) ? 5 : 6) : bit(13) ? 13 : 11;
    if (items.shaft && items.cube && items.amulet) return bit(6) ? 3 : bit(3) ? 2 : 4;
    if (items.staff) return bit(10) ? 5 : 6;
    if (items.scroll && !bit(3)) return 1;
    const bool lost = (cube_dropped && cubes == 0) || (amulets == 0 && altar_used) || (shaft_dropped && shafts == 0);
    if (bit(3)) return 2;
    if (items.amulet || items.shaft || items.cube) return 4;
    return lost ? 9 : 0;
}

// A quest chest opened (OperateFns 40 / 41 / 39: FUN_00599c10,
// FUN_00599cf0, FUN_00599df0): its part for each player who wants one
// (the scroll: no bit 0 or 3; the shaft, identified: no bit 0, no shaft
// or staff; the Cube: none carried). The caller adds the act's chest
// class forced magic (FUN_00585b90, EDX 4) and rand(5) + 5 gold piles
// on the quest seed.
auto HoradricStaffQuest::chest(int operate_fn, const QuestBits& quest_bits, const Items& items) -> std::string {
    if (operate_fn == kScrollChest) return !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 3) ? "tr1" : "";
    if (operate_fn == kShaftChest) {
        if (quest::bit(quest_bits, kQuest, 0) || items.shaft || items.staff) return "";
        shaft_dropped = true;
        return "msf";
    }
    if (operate_fn != kCubeChest || items.cube) return "";
    cube_dropped = true;
    return "box";
}

auto HoradricStaffQuest::pick(const QuestBits& quest_bits, const Items& items) -> Pick {
    if (items.staff) return quest::bit(quest_bits, kQuest, 10) ? Pick{ false, 5 } : Pick{ true, 4 };
    Pick out;
    if (items.cube) { if (!quest::bit(quest_bits, kQuest, 6)) return { true, 3 }; out.block = 9; }
    if (items.scroll) { if (!quest::bit(quest_bits, kQuest, 3)) return { true, 0 }; out.block = 6; }
    if (items.amulet) { if (!quest::bit(quest_bits, kQuest, 4)) return { true, 1 }; out.block = 7; }
    if (items.shaft) { if (!quest::bit(quest_bits, kQuest, 5)) return { true, 2 }; out.block = 8; }
    return out;
}

}  // namespace d2d::rules
