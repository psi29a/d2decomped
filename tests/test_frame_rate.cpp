// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The client's frame-rate window against game.exe (frame_rate_cases.inc, tools/emu/frame_rate.py): FUN_0044cce0
// on random states, the rate then read through FUN_0044dae0; FrameRate::tick leaves every field as game.exe does.
#include <light.hpp>

#include <cstdint>
#include <cstdio>
#include <exception>

namespace {

struct RateCase {
    std::uint32_t now, since, frames, debug_frames, fps, debug_rate;
    std::uint32_t fps_after, debug_rate_after, since_after, frames_after, debug_frames_after;
};

constexpr RateCase kCases[] = {
#include "frame_rate_cases.inc"
};

}  // namespace

int main() try {
    int checked = 0;
    for (const auto& row : kCases) {
        d2d::rules::FrameRate rate;
        rate.since_ms = row.since;
        rate.frames = int(row.frames);
        rate.debug_frames = int(row.debug_frames);
        rate.fps = int(row.fps);
        rate.debug_rate = int(row.debug_rate);
        rate.tick(row.now);
        if (std::uint32_t(rate.fps) != row.fps_after || std::uint32_t(rate.debug_rate) != row.debug_rate_after || rate.since_ms != row.since_after
            || std::uint32_t(rate.frames) != row.frames_after || std::uint32_t(rate.debug_frames) != row.debug_frames_after) {
            std::fprintf(stderr, "case %d (now %u since %u): d2d fps %d since %u, game.exe fps %u since %u\n", checked, row.now, row.since, rate.fps,
                         rate.since_ms, row.fps_after, row.since_after);
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d frame-rate windows as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_frame_rate: %s\n", error.what());
    return 1;
}
