// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for render/object_frames.hpp: an object's frame in its mode.
#include "render/object_frames.hpp"

#include "render/world_view.hpp"

#include <gamedata.hpp>
#include <npc.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <string_view>

namespace d2d::client {

// FrameDelta as written: a look shared by several units (a town portal's)
// has no one seed to vary it by (object_frame_delta).
void object_timing(const d2d::game::Npc& object, std::string_view mode, Unit& unit) {
    const int index = d2d::game::mode_index(mode);
    const auto slot = std::size_t(index);
    unit.frames = object.frames[slot];
    unit.loop_from = object.loop_from[slot];
    unit.frame_delta = object.frame_delta[slot];
    unit.hold = !(object.cycle >> index & 1);
}

// A counter (8.8) from Start at FrameDelta a tick (FUN_00624390), held on
// FrameCnt - 1 (CycleAnim 0) or back to Start past FrameCnt; FrameCnt 1
// never moves (FUN_004bcbb0). The time it returns lands the anim's own
// rate on that frame.
std::uint32_t object_elapsed(const Unit& unit, std::uint32_t elapsed) {
    if (!unit.frames || !unit.anim) return elapsed;
    const std::uint32_t frames = unit.frames, start = unit.loop_from;
    const std::uint64_t counter = std::uint64_t(start) * 256u + std::uint64_t(elapsed / 40u) * unit.frame_delta;
    std::uint64_t frame = start;
    if (frames > 1 && start < frames - 1u) {
        if (unit.hold) frame = std::min<std::uint64_t>(counter / 256u, frames - 1u);
        else if (counter < std::uint64_t(frames) * 256u) frame = counter / 256u;
        else frame = (start * 256u + (counter - start * 256u) % ((frames - start) * 256u)) / 256u;
    }
    return std::uint32_t(frame) * std::max<std::uint32_t>(unit.anim->ms_per_frame(), 1);
}

}  // namespace d2d::client
