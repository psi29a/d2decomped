// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game dt1 palette font dc6 dcc cof
// test-sources: apps/d2d/render/object_frames.cpp
// test-includes: apps/d2d
// A town portal's frame, as view_units draws it (object_timing, then
// object_elapsed): objects.txt row 59 (TP) gives OP FrameCnt1 15 at
// FrameDelta1 200 with CycleAnim1 0, ON 15 frames at 200 with CycleAnim2 1.
// Its COF's animdata rate (TPOPHTH: 15 frames at 256) ends OP at 600 ms,
// before the nominal 768 ms opening (kPortalOpenMs): drawn at that rate
// the opening wrapped back to its first frames (FUN_004bcbb0 holds it).

#include "render/object_frames.hpp"
#include "render/world_view.hpp"
#include "scene.hpp"

#include <ds1.hpp>
#include <level.hpp>
#include <npc.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <sstream>
#include <stdexcept>

int main() try {
    d2d::game::Npc portal;
    portal.root = "objects";
    portal.frames[1] = 15;
    portal.frames[2] = 15;
    portal.frame_delta[1] = 200;
    portal.frame_delta[2] = 200;
    portal.order[1] = 1;
    portal.order[2] = 2;
    portal.cycle = 0b100;   // CycleAnim2 only: ON loops, OP holds

    d2d::client::Scene::PlayerAnim anim;   // animdata's TPOPHTH / TPONHTH
    anim.speed = 256;
    anim.frames = 15;
    const auto per_frame = anim.ms_per_frame();
    const auto frame_at = [&](const d2d::client::Unit& unit, std::uint32_t elapsed) { return d2d::client::object_elapsed(unit, elapsed) / per_frame % 15; };

    d2d::client::Unit opening;
    opening.anim = &anim;
    d2d::client::object_timing(portal, "OP", opening);
    assert(opening.frames == 15 && opening.frame_delta == 200 && opening.hold && opening.order == 1);
    // Each tick on, never back, and on its last frame by ON (768 ms: tick 19).
    std::uint32_t last = 0;
    for (std::uint32_t elapsed = 0; elapsed < 768; elapsed += 8) {
        const auto frame = frame_at(opening, elapsed);
        assert(frame == std::min<std::uint32_t>(elapsed / 40 * 200 / 256, 14));
        assert(frame >= last);
        last = frame;
    }
    assert(last == 14);
    assert(frame_at(opening, 700) == 13);   // animdata's rate: (700 / 40) % 15 = 2, the wrap
    assert(frame_at(opening, 5000) == 14);  // held

    d2d::client::Unit open;
    open.anim = &anim;
    d2d::client::object_timing(portal, "ON", open);
    assert(!open.hold && open.order == 2);
    assert(frame_at(open, 19 * 40) == 14);   // 3800 / 256
    assert(frame_at(open, 20 * 40) == 0);    // 4000 past 15 * 256: back to Start 0
    // portal_seed.py: three assignments at the same spot in a room seeded
    // with 1. The first two arrive opening, the third arrives already open.
    d2d::game::Level level;
    level.rooms.resize(1);
    level.room1_seeds = { 1 };
    d2d::game::View view;
    view.level = &level;
    portal.sync = false;
    view.portals.push_back({ 2, 3, 1, 100, 0 });
    d2d::client::assign_portals(view, {}, portal, 100, 768);
    const auto first = view.portals.front().animation;
    assert(first.opening == 210 && first.open == 193 && first.opening_ms == 19 * 40);
    assert(level.client_rooms.at(0).low == 0x6ac6935fu);
    const auto previous = view.portals;
    view.portals.front().animation = {};
    view.portals.push_back({ 2, 3, 1, 200, 22 });
    view.portals.push_back({ 2, 3, 1, 200, 20 });   // Cain's object 189
    view.portals.push_back({ 2, 3, 1, 200, 2 });   // permanent portal
    d2d::client::assign_portals(view, previous, portal, 200, 768);
    assert(view.portals.front().animation.start == 100);
    const auto second = view.portals[1].animation;
    assert(second.opening == 188 && second.open == 192 && second.opening_ms == 21 * 40);
    assert(!view.portals[2].animation.open && level.client_rooms[0].low == 0x2f2ed81bu);
    const auto before = view.portals;
    view.portals.front().born = 300;
    d2d::client::assign_portals(view, before, portal, 1200, 768);
    const auto late = view.portals.front().animation;
    assert(!late.opening_ms && late.open == 190 && late.start == 1200);
    assert(level.client_rooms[0].low == 0x280687c4u);
    // A town twin arrives ON even at age zero. Its first rate comes from
    // the camp's preset room, without a generated Level::rooms entry.
    d2d::game::Level camp;
    camp.ds1 = d2d::ds1::Map(9, 9, 1, 1);
    camp.client_rooms.emplace_back(1);
    view.level = &camp;
    view.portals = { { 2, 3, 2, 100, 1 } };
    d2d::client::assign_portals(view, {}, portal, 100, 768);
    assert(view.portals.front().animation.open == 210 && !view.portals.front().animation.opening_ms);
    assert(camp.client_rooms[0].low == 0x6ac6935fu);
    // Replay the first assignment after unrelated units advanced the room.
    view.level = &level;
    view.portals = { { 2, 3, 1, 100, 0 } };
    level.client_rooms[0] = d2d::rules::Rng{ 1 };
    std::stringstream trace;
    d2d::client::assign_portals(view, {}, portal, 100, 768, { 3, nullptr, &trace });
    assert(trace.str() == "TP1 3 0 0 2 3 1 6ac6935f\n");
    trace << "TP1 3 0 0 2 3 2 6ac6935f\n";
    view.portals.front().born = 105;   // the replay clock differs
    d2d::client::assign_portals(view, {}, portal, 110, 768, { 3, &trace });
    const auto replayed = view.portals.front().animation;
    assert(replayed.start == 110 && replayed.opening == 210 && replayed.open == 193 && replayed.opening_ms == 760);
    assert(level.client_rooms[0].low == 0x2f2ed81bu);
    const auto retained = view.portals;
    d2d::client::assign_portals(view, retained, portal, 120, 768, { 3, &trace });
    // Re-entry in ON before the nominal opening expires.
    d2d::client::assign_portals(view, {}, portal, 140, 768, { 3, &trace });
    assert(view.portals.front().animation.open == 210 && !view.portals.front().animation.opening_ms);
    for (const char* row : { "", "TP1 4 0 0 2 3 2 1", "TP1 3 0 0 2 3 3 1",
                             "TP1 3 0 0 2 3 1 100000000" }) {
        std::istringstream bad(row);
        try {
            d2d::client::assign_portals(view, {}, portal, 140, 768, { 3, &bad });
            assert(false);
        } catch (const std::runtime_error&) {}
    }
    std::ostringstream history;
    level.room1_seeds[0] = 2;
    level.client_room_starts[0] = 1;
    d2d::client::assign_portals(view, {}, portal, 140, 768, { 3, nullptr, nullptr, &history });
    assert(history.str() == "RNG1 3 0 0 2 3 1 0 d58d2424 2 d58d2424 0\n");
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
