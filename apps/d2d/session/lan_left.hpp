// SPDX-License-Identifier: GPL-3.0-or-later
// A player off a LAN game: the line the others get (docs/research/re/net-join.md "Leaving").
#pragma once

#include <world.hpp>
#include <world/events.hpp>

#include <cstdint>
#include <string>
#include <utility>

namespace d2d::client {

// S->C 0x5a's event is 3 for one who left (5303d0) and 0 for one whose connection failed (FUN_0052caf0).
[[nodiscard]] inline d2d::game::ev::Message lan_left(std::string name, bool dropped) {
    return { d2d::game::ev::Message::left, std::move(name), {}, dropped ? 1 : 0 };
}

// Its line's string: " dropped due to timeout." after the name, or "%s left our world...".
[[nodiscard]] constexpr std::uint16_t lan_left_string(int sub) { return sub == 1 ? 0xe37 : 0xe3a; }

}  // namespace d2d::client
