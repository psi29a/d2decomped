// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// test-sources: apps/d2d/session/host_leap.cpp
// test-includes: apps/d2d
// Another player's leap in a joined game (apps/d2d/session/host_leap.hpp), as FUN_004c8c60 runs it: on its feet to the first
// event, up and over at the Run velocity, down no sooner than the second event, and on it while the rest plays.
#include "session/host_leap.hpp"

#include <motion.hpp>
#include <sequences.hpp>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <span>
#include <stdexcept>

namespace {

void check(bool right, const char* what) { if (!right) throw std::runtime_error(what); }

int height(const d2d::client::LeapPose& pose) {
    d2d::rules::MotionRecord arc;
    arc.toss = pose.jump;
    return -d2d::rules::motion_draw(arc, pose.jump_step).z;
}

}  // namespace

int main() try {
    using d2d::client::HostLeap;
    constexpr d2d::rules::SeqFrame kRows[] = { { 8, 0, 0 }, { 8, 1, 1 }, { 8, 2, 0 }, { 8, 3, 3 }, { 8, 4, 1 }, { 8, 5, 1 } };
    const auto [takeoff, landing] = d2d::client::leap_rows(kRows);
    check(takeoff == 1 && landing == 4, "the first two event-1 rows");
    check(d2d::client::leap_rows(std::span(kRows).first(4)).second == -1, "no landing row");

    // Two cells, ten subtiles, at Run 9: 18 frames, past the landing's row.
    constexpr std::uint32_t kBegan = 1000, kRow = 40, kUp = kBegan + kRow, kDown = kUp + 18 * 40;
    const HostLeap far_one({ 3.f, 7.f }, { 5.f, 7.f }, takeoff, landing, 6, kRow, 9, kBegan);
    check(far_one.at(kUp - 1).x == 3.f && far_one.at(kUp - 1).jump.frames == 0, "on its feet before the takeoff");
    int highest = 0;
    float last_x = 3.f;
    for (std::uint32_t now = kUp; now < kDown; now += 40) {
        const auto pose = far_one.at(now);
        check(pose.jump == d2d::rules::leap_toss(10, 9) && pose.row < landing && !pose.over, "in the air, held before its landing row");
        check(pose.x >= last_x && pose.y == 7.f, "on along its line");
        last_x = pose.x;
        highest = std::max(highest, height(pose));
    }
    check(highest > 60, "an arc");
    check(std::abs(far_one.at(kUp + 9 * 40).x - 4.0125f) < 0.001f, "half way at the Run velocity");
    const auto down = far_one.at(kDown);
    check(down.x == 5.f && down.jump.frames == 0 && down.row == landing && !down.over, "there and down");
    check(far_one.at(kDown + 2 * kRow).over && far_one.at(kDown + 2 * kRow).x == 5.f, "over, and still there");

    // A subtile: there long before its landing row, which it waits for.
    const HostLeap short_one({ 3.f, 7.f }, { 3.2f, 7.f }, takeoff, landing, 6, 200, 9, kBegan);
    check(short_one.at(kBegan + 799).row == 3 && short_one.at(kBegan + 799).x == 3.2f, "waits for its landing row");
    check(short_one.at(kBegan + 800).row == landing, "lands on it");
    // The world's clock wraps.
    const HostLeap late({ 3.f, 7.f }, { 5.f, 7.f }, takeoff, landing, 6, kRow, 9, 0xffffffd8u);
    check(late.at(0).jump.frames > 0 && late.at(18 * 40).x == 5.f, "over the clock's wrap");
    // ... between its landing row and where the flight ends.
    const HostLeap split({ 3.f, 7.f }, { 5.f, 7.f }, takeoff, landing, 6, kRow, 9, 0xffffff38u);
    check(split.at(0xffffffd8u).jump.frames > 0 && split.at(0x22f).jump.frames > 0 && split.at(0x230).x == 5.f, "still up at its landing row, before the wrap");
    std::puts("OK: a joined game's leaps");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_host_leap: %s\n", error.what());
    return 1;
}
