// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for render/object_frames.hpp: an object's frame in its mode.
#include "render/object_frames.hpp"

#include "render/world_view.hpp"

#include <gamedata.hpp>
#include <level.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <rules.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <ios>
#include <limits>
#include <ostream>
#include <span>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace d2d::client {

// One row per client assignment, including re-entry. Keep the local room
// draw independent of playback so replay only affects the portal itself.
static void trace_portal(PortalTrace trace, const d2d::game::Level& level, int room, const d2d::game::View::Portal& portal,
                         d2d::rules::Rng& seed, bool& opening) {
    std::ostringstream key;
    key.precision(std::numeric_limits<float>::max_digits10);
    key << (trace.history ? "RNG1 " : "TP1 ") << trace.map_seed << ' ' << level.id << ' ' << portal.which << ' '
        << portal.x << ' ' << portal.y << ' ';
    if (trace.replay) {
        std::string row;
        if (!std::getline(*trace.replay, row) || !row.starts_with(key.str()))
            throw std::runtime_error("Missing or mismatched portal assignment for " + key.str());
        std::istringstream values(row.substr(key.str().size()));
        int mode;
        std::int64_t low;
        std::string extra;
        if (!(values >> mode >> std::hex >> low) || (mode != 1 && mode != 2)
            || low < 0 || low > 0xffffffffLL || values >> extra)
            throw std::runtime_error("Invalid portal mode or seed for " + key.str());
        opening = mode == 1;
        seed = d2d::rules::Rng{ std::uint32_t(low) };
    }
    if (trace.history) {
        const auto index = std::size_t(room);
        key << (opening ? 1 : 2) << ' ' << room << ' ' << std::hex << seed.low;
        // The low word alone can recur. Match both words against the room
        // start in force after client_unit_seed handled any relevel.
        if (index < level.client_rooms.size() && index < level.client_room_starts.size()) {
            const auto& state = level.client_rooms[index];
            key << ' ' << level.client_room_starts[index] << ' ' << state.low << ' ' << state.high;
        } else {
            key << " unavailable";
        }
        if (!(*trace.history << key.str() << std::endl))
            throw std::runtime_error("Cannot write portal RNG history");
    }
    if (trace.record) {
        key << (opening ? 1 : 2) << ' ' << std::hex << seed.low;
        if (!(*trace.record << key.str() << std::endl))
            throw std::runtime_error("Cannot write portal assignment");
    }
}

// S->C 0x51 (handler at 0x45cbd0): FUN_00465fd0 draws from the client room once,
// then FUN_004bc720 rates the assigned mode. An assignment already in ON
// takes the first roll, not the second. Repeated snapshots aren't new units.
void assign_portals(d2d::game::View& view, std::span<const d2d::game::View::Portal> previous,
                    const d2d::game::Npc& look, std::uint32_t now, std::uint32_t server_open_ms,
                    PortalTrace trace) {
    if (!view.level) return;
    for (auto& portal : view.portals) {
        if (portal.which == int(d2d::game::World::kGamePortals)
            || d2d::game::World::portal_object(std::size_t(portal.which)) != d2d::rules::object_ids::kTownPortal) continue;
        const auto old = std::ranges::find_if(previous, [&](const auto& other) {
            return other.which == portal.which && other.born == portal.born && other.x == portal.x && other.y == portal.y;
        });
        if (old != previous.end() && old->animation.open) {
            portal.animation = old->animation;
            continue;
        }
        const int room = d2d::game::room_of(*view.level, portal.x, portal.y);
        auto seed = view.level->rooms.empty() && room >= 0 && std::size_t(room) < view.level->client_rooms.size()
            ? d2d::rules::Rng{ view.level->client_rooms[std::size_t(room)].next() }
            : d2d::game::client_unit_seed(*view.level, room);
        auto& anim = portal.animation;
        anim = {};
        anim.start = now;
        // FUN_0056cf40 creates the town twin (odd slot) directly in mode 2.
        bool opening = portal.which % 2 == 0 && now - portal.born < server_open_ms;
        if (trace.record || trace.replay || trace.history) trace_portal(trace, *view.level, room, portal, seed, opening);
        if (opening) {
            anim.opening = std::uint16_t(d2d::game::object_frame_delta(look.frame_delta[1], look.sync, seed));
            if (!look.sync) seed(look.frame_delta[1] >> 3);
            // FUN_004bcbb0 tests the counter before adding this tick's delta.
            const int remaining = std::max(int(look.frames[1]) - 1 - int(look.loop_from[1]), 0) * 256;
            anim.opening_ms = anim.opening ? std::uint32_t((remaining + anim.opening - 1) / anim.opening + 1) * 40u : server_open_ms;
        }
        anim.open = std::uint16_t(d2d::game::object_frame_delta(look.frame_delta[2], look.sync, seed));
    }
}

void object_timing(const d2d::game::Npc& object, std::string_view mode, Unit& unit) {
    const int index = d2d::game::mode_index(mode);
    const auto slot = std::size_t(index);
    unit.order = object.order[slot];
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
