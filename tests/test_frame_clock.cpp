// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// The frame clock main's loop reads (apps/d2d/frame_clock.hpp): the default WallClock gives what the
// loop's own expression gave before the seam (milliseconds since the start, as a 32-bit value, across
// the 32-bit wrap), and the SteppingClock moves one 40 ms World tick a frame whatever the wall says.
// Also the choice between them (wall by default) and the refusal of stepping without --headless.
#include "frame_clock.hpp"
#include "options.hpp"

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <random>

namespace {

std::uint64_t g_wall = 0;   // the fake wall clock: SDL_GetTicks' place
std::uint64_t fake_wall() { return g_wall; }

}  // namespace

int main() try {
    using d2d::client::SteppingClock;
    using d2d::client::WallClock;

    // WallClock against the expression main had: `std::uint32_t(SDL_GetTicks() - start_ticks)`.
    std::mt19937_64 random(0x2d2d);
    long cases = 0;
    for (int run = 0; run < 2000; ++run) {
        const std::uint64_t start = run < 4 ? std::uint64_t(run) * 0xffffffffull : random() >> (random() % 40);
        g_wall = start;
        WallClock clock(&fake_wall);
        for (int frame = 0; frame < 500; ++frame) {
            g_wall += random() % (run % 3 == 0 ? 0x1'0000'0000ull : 100);   // a frame, or a stall past the 32-bit wrap
            assert(clock.now_ms() == std::uint32_t(g_wall - start));
            ++cases;
        }
    }
    // The start is read when the clock is made, not at the first frame.
    g_wall = 5000;
    WallClock late(&fake_wall);
    g_wall = 5017;
    assert(late.now_ms() == 17);
    // An event's own time is on the same clock, however late its frame; the stepping clock has none.
    assert(late.at(5010) == 10);
    assert(SteppingClock().at(5010) == 0);

    // SteppingClock: frame n is at n * 40 ms, and the wall moves nothing.
    SteppingClock stepping;
    g_wall = 1;
    for (std::uint32_t frame = 1; frame <= 100000; ++frame) {
        g_wall += frame % 7 == 0 ? 123456789 : 0;   // a stalled host, a fast one
        assert(stepping.now_ms() == frame * d2d::client::kFrameTickMs);
    }
    // The seam's choice: stepping only when asked for, the wall by default; stepping is refused without --headless.
    assert(d2d::client::Options{}.frame_clock == "wall");
    g_wall = 9000;
    auto chosen = d2d::client::make_frame_clock(d2d::client::Options{}.frame_clock, &fake_wall);
    g_wall = 9123;
    assert(chosen->now_ms() == 123);   // the wall since it was made
    chosen = d2d::client::make_frame_clock("stepping", &fake_wall);
    assert(chosen->now_ms() == d2d::client::kFrameTickMs && chosen->now_ms() == 2 * d2d::client::kFrameTickMs);
    assert(!d2d::client::frame_clock_refusal("wall", false) && !d2d::client::frame_clock_refusal("wall", true));
    assert(!d2d::client::frame_clock_refusal("stepping", true));
    assert(d2d::client::frame_clock_refusal("stepping", false));
    std::printf("frame clock: ok, %ld wall cases alike, 100000 steps\n", cases);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_frame_clock: %s\n", error.what());
    return 1;
}
