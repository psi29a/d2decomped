// SPDX-License-Identifier: GPL-3.0-or-later
// How long an item lies on the floor before the server takes it away
// (docs/research/re/items-lifecycle.md "Ground items' time"). Each item has
// a deadline frame (game +0xa8, item data +0x24); every 1500th frame the
// floors are swept. An item whose room has gone (no player near) is kept
// as a record with a fresh deadline and swept on its own test; when its
// room comes back the item gets at least 15000 frames more. Checked
// against game.exe's own code by tools/emu/ground_expiry.py
// (tests/test_ground_expiry.cpp).
#pragma once

#include "rules.hpp"

#include <d2s_items.hpp>

#include <cstdint>
#include <optional>

namespace d2d::rules {

inline constexpr std::int32_t kGroundSweepFrames = 1500;   // 0x5dc: a minute at 25 frames a second
inline constexpr std::uint32_t kGroundWakeFrames = 15000;  // 0x3a98

// What the deadline reads of an item.
struct GroundLife {
    bool quest = false;            // Items +0x12a
    int quality = 2;               // 1 low .. 9 tempered
    bool gold = false;             // its type is ItemTypes row 4, gold
    int coins = 0;                 // stat 0xe
    bool socket_filler = false;    // of ItemTypes row 0x35, sock (type or type2, by Equiv)
};
[[nodiscard]] GroundLife ground_life(const Tables& tables, const d2d::d2s::Item& item, int coins);

// The frame an item on the floor goes, from `frame`; 0 never.
[[nodiscard]] std::uint32_t ground_deadline(const GroundLife& life, std::uint32_t frame);

// The frames the floors are swept on.
constexpr bool ground_sweep_frame(std::uint32_t frame) { return static_cast<std::int32_t>(frame) % kGroundSweepFrames == 0; }

// The sweep's test for an item in a room that's up.
constexpr bool ground_due(std::uint32_t deadline, std::uint32_t frame) {
    return deadline != 0 && static_cast<std::int32_t>(deadline) <= static_cast<std::int32_t>(frame);
}

// Its test for an item kept while its room is gone.
constexpr bool asleep_due(std::uint32_t deadline, std::uint32_t frame) {
    return deadline != 0 && static_cast<std::int32_t>(deadline) < static_cast<std::int32_t>(frame);
}

// A kept item as its room comes back: its new deadline, none when it's gone.
[[nodiscard]] std::optional<std::uint32_t> ground_wake(std::uint32_t deadline, std::uint32_t frame);

}  // namespace d2d::rules
