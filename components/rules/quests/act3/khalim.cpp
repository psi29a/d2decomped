// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of khalim.hpp's functions; their notes are in the header.
#include "khalim.hpp"

#include <quest.hpp>

#include <array>
#include <cstddef>
#include <optional>
#include <string_view>
#include <vector>

namespace d2d::rules {

// An item event's direct send (FUN_005b8210 -> FUN_005b81c0). The Will
// changes record +0xb to 7 when it was nonzero, then the repeated prerequisite
// test suppresses its otherwise apparent state-5 / state-6 sends
// (0x5b833a..0x5b8350).
auto KhalimQuest::pickup_log_state(QuestBits const& quest_bits, std::string_view code, const Parts& parts) -> std::optional<int> {
    if (!quest::bit(quest_bits, 0xf, 0) || quest::bit(quest_bits, kQuest, 0)) return std::nullopt;
    if (code == kWillCode) {
        if (log != 0) log = 7;
        return std::nullopt;
    }
    if (code == kFlailCode) {
        if (!parts.eye) return 1;
        if (!parts.brain) return 2;
        if (!parts.heart) return 4;
        return quest::bit(quest_bits, kQuest, 5) ? 7 : 5;
    }
    if (code == kEyeCode) {
        if (!parts.brain) return 2;
        if (!parts.flail) return 3;
        if (!parts.heart) return 4;
        return 7;
    }
    if (code == kHeartCode) {
        if (!parts.brain) return 2;
        if (!parts.flail) return 3;
        if (!parts.eye) return 1;
        return 7;
    }
    if (code == kBrainCode) {
        if (!parts.heart) return 4;
        if (!parts.flail) return 3;
        if (!parts.eye) return 1;
        return 7;
    }
    return std::nullopt;
}

void KhalimQuest::join(const QuestBits& quest_bits, const Parts& parts) {
    if (quest::bit(quest_bits, kQuest, 0)) { open = false; stairs_open = true; return; }
    const bool any = parts.eye || parts.brain || parts.heart || parts.flail || parts.will;
    if (quest::bit(quest_bits, kQuest, 7) || quest::bit(quest_bits, kQuest, 2) || any) { state = 2; log = 7; }
}

auto KhalimQuest::chain() -> bool {
    if (!open || state == 5) return false;
    if (state == 0) state = 1;
    return true;
}

void KhalimQuest::said(QuestBits& quest_bits, int npc, int string) {
    if (npc != kCain) return;
    switch (string) {
    case kTells: quest::state_to(state, 2); quest::set(quest_bits, kQuest, 2); told_pending = true; break;
    case kHeart: quest::set(quest_bits, kQuest, 6); break;
    case kEye: quest::set(quest_bits, kQuest, 3); break;
    case kBrain: quest::set(quest_bits, kQuest, 4); break;
    case kFlail: quest::set(quest_bits, kQuest, 5); break;
    case kWill: quest::set(quest_bits, kQuest, 7); break;
    default: break;
    }
}

auto KhalimQuest::talk(const QuestBits& quest_bits, int npc, const Parts& parts, bool orb_whole) const -> std::vector<QuestMsg> {
    if (npc != kCain) return {};
    static constexpr std::array<int, 6> kStrings{ kTells, kEye, kHeart, kBrain, kFlail, kWill };
    auto block = [&](int index) { return std::vector<QuestMsg>{ { kStrings[std::size_t(index % 6)], index < 6 } }; };
    if (state != 0 && !quest::bit(quest_bits, kQuest, 2)) return block(0);
    if (parts.will && !quest::bit(quest_bits, kQuest, 7) && orb_whole) return block(5);
    if (parts.flail && !quest::bit(quest_bits, kQuest, 5)) return block(4);
    if (parts.eye && !quest::bit(quest_bits, kQuest, 3)) return block(1);
    if (parts.heart && !quest::bit(quest_bits, kQuest, 6)) return block(2);
    if (parts.brain && !quest::bit(quest_bits, kQuest, 4)) return block(3);
    const int count = int(parts.flail) + int(parts.eye) + int(parts.heart) + int(parts.brain);
    if (count == 0) {
        if (parts.will) return block(11);
        return quest::bit(quest_bits, kQuest, 2) ? block(6) : std::vector<QuestMsg>{};
    }
    if (parts.flail) return block(10);
    if (parts.heart) return block(8);
    if (parts.eye) return block(7);
    if (parts.brain) return block(9);
    return block(6);
}

auto KhalimQuest::alert(const QuestBits& quest_bits, int npc, const Parts& parts, bool orb_whole) const -> bool {
    if (npc != kCain) return false;
    if (state != 0 && !quest::bit(quest_bits, kQuest, 2)) return true;
    if (parts.flail && !quest::bit(quest_bits, kQuest, 5)) return true;
    if (parts.eye && !quest::bit(quest_bits, kQuest, 3)) return true;
    if (parts.heart && !quest::bit(quest_bits, kQuest, 6)) return true;
    if (parts.brain && !quest::bit(quest_bits, kQuest, 4)) return true;
    if (parts.will && !quest::bit(quest_bits, kQuest, 7) && orb_whole) return true;
    return parts.flail && parts.eye && parts.heart && parts.brain && !quest::bit(quest_bits, kQuest, 5);
}

auto KhalimQuest::pull_lever() -> bool {
    if (stairs_open) return false;
    stairs_open = true;
    return true;
}

auto KhalimQuest::log_state(const QuestBits& quest_bits, const Parts& parts, bool orb_smashed) const -> int {
    if (!quest::bit(quest_bits, 0xf, 0)) return 0;
    // unverified (source: the other records' logs): FUN_005bd850 has no done case.
    if (quest::bit(quest_bits, kQuest, 0)) return quest::bit(quest_bits, kQuest, 13) ? 0xd : 0xb;
    const bool told = quest::bit(quest_bits, kQuest, 2);
    if (parts.will) return orb_smashed ? 0xc : 6;
    const int count = int(parts.flail) + int(parts.eye) + int(parts.heart) + int(parts.brain);
    if (count == 4) return quest::bit(quest_bits, kQuest, 5) ? 5 : 7;
    if (count != 0) {
        if (!parts.eye) return 1;
        if (!parts.brain) return 2;
        if (!parts.heart) return 4;
        return parts.flail ? 7 : 3;
    }
    return told || (open && state > 1) ? 1 : 0;
}

}  // namespace d2d::rules
