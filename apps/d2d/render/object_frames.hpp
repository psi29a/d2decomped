// SPDX-License-Identifier: GPL-3.0-or-later
// An object's frame in its mode: its objects.txt FrameCnt / Start /
// FrameDelta / CycleAnim, carried on its drawn Unit.
#pragma once

#include <cstdint>
#include <string_view>

namespace d2d::game { struct Npc; }

namespace d2d::client {

struct Unit;

// Puts the object's FrameCnt, Start and FrameDelta (as written) for `mode`
// on the unit, and holds the last frame where CycleAnim doesn't loop.
void object_timing(const d2d::game::Npc& object, std::string_view mode, Unit& unit);
// The unit's time into its mode as the client steps its frame, at the
// anim's own rate; the time unchanged without a FrameCnt.
std::uint32_t object_elapsed(const Unit& unit, std::uint32_t elapsed);

}  // namespace d2d::client
