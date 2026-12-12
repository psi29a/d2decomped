// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game dt1 palette font dc6 dcc cof
// test-sources: apps/d2d/render/object_frames.cpp
// test-includes: apps/d2d
// A town portal's frame, as view_units draws it (object_timing, then
// object_elapsed): objects.txt row 59 (TP) gives OP FrameCnt1 15 at
// FrameDelta1 200 with CycleAnim1 0, ON 15 frames at 200 with CycleAnim2 1.
// Its COF's animdata rate (TPOPHTH: 15 frames at 256) ends OP at 600 ms,
// before d2d switches to ON at 768 ms (kPortalOpenMs): drawn at that rate
// the opening wrapped back to its first frames (FUN_004bcbb0 holds it).

#include "render/object_frames.hpp"
#include "render/world_view.hpp"
#include "scene.hpp"

#include <npc.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

int main() try {
    d2d::game::Npc portal;
    portal.root = "objects";
    portal.frames[1] = 15;
    portal.frames[2] = 15;
    portal.frame_delta[1] = 200;
    portal.frame_delta[2] = 200;
    portal.cycle = 0b100;   // CycleAnim2 only: ON loops, OP holds

    d2d::client::Scene::PlayerAnim anim;   // animdata's TPOPHTH / TPONHTH
    anim.speed = 256;
    anim.frames = 15;
    const auto per_frame = anim.ms_per_frame();
    const auto frame_at = [&](const d2d::client::Unit& unit, std::uint32_t elapsed) { return d2d::client::object_elapsed(unit, elapsed) / per_frame % 15; };

    d2d::client::Unit opening;
    opening.anim = &anim;
    d2d::client::object_timing(portal, "OP", opening);
    assert(opening.frames == 15 && opening.frame_delta == 200 && opening.hold);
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
    assert(!open.hold);
    assert(frame_at(open, 19 * 40) == 14);   // 3800 / 256
    assert(frame_at(open, 20 * 40) == 0);    // 4000 past 15 * 256: back to Start 0
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
