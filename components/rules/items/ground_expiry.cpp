// SPDX-License-Identifier: GPL-3.0-or-later
#include "ground_expiry.hpp"

#include "cube.hpp"
#include "rules.hpp"

#include <d2s_items.hpp>

#include <cstdint>
#include <optional>

namespace d2d::rules {

// FUN_00558a10's reads: the quest flag (FUN_00628cd0, Items +0x12a), the
// quality (FUN_00627e70), the type (FUN_0062b400 -> FUN_00628700, Items
// +0x11e; row 4 is gold) and stat 0xe, and sock (FUN_0062beb0 ->
// FUN_00629bb0 with 0x35: the type's Equiv, then type2's).
GroundLife ground_life(const Tables& tables, const d2d::d2s::Item& item, int coins) {
    GroundLife life;
    const auto base = tables.item_base.find(item.code);
    life.quest = base != tables.item_base.end() && base->second.quest;
    life.quality = item.quality;
    const auto info = tables.item_info.find(item.code);
    life.gold = info != tables.item_info.end() && info->second.type == "gold";
    life.coins = coins;
    life.socket_filler = item_of_type(tables, item.code, "sock");
    return life;
}

// FUN_00558a10 (ECX game, EDX item): a quest item 0; magic (4) 30000
// frames on; set, rare, unique, crafted, tempered (5..9) 45000; gold
// 45000 over 10000 coins, else 15000; sock 30000; the rest 15000. The
// frame + 32-bit add wraps as game.exe's does.
std::uint32_t ground_deadline(const GroundLife& life, std::uint32_t frame) {
    if (life.quest) return 0;
    std::uint32_t frames = 15000;
    if (life.quality == 4) frames = 30000;
    else if (static_cast<std::uint32_t>(life.quality) - 5u < 5u) frames = 45000;   // ADD EAX,-5; CMP EAX,4; JA: 32-bit, unsigned
    else if (life.gold) frames = life.coins > 10000 ? 45000 : 15000;
    else if (life.socket_filler) frames = 30000;
    return frame + frames;
}

// FUN_00541ac0 drops a record whose deadline (+4) isn't 0 and the frame is
// past (`CMP [EBX+0xa8], EAX; JG`, 0x541ad9); FUN_00541990 makes the rest
// again with deadline 0 kept, else the frame + 15000 when that's later
// (`CMP EBX, ECX; JGE`, 0x5419f5).
std::optional<std::uint32_t> ground_wake(std::uint32_t deadline, std::uint32_t frame) {
    if (asleep_due(deadline, frame)) return std::nullopt;
    const std::uint32_t least = frame + kGroundWakeFrames;
    if (deadline == 0 || static_cast<std::int32_t>(deadline) >= static_cast<std::int32_t>(least)) return deadline;
    return least;
}

}  // namespace d2d::rules
