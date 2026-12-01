// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Trapped souls, stashes and evil urns (clickables.hpp) against stock 1.14d's
// own handlers, run by tools/emu/clickables.py. No game data needed at runtime.
#include <clickables.hpp>
#include <rules.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>

namespace {
#include "clickables_cases.inc"
}  // namespace

int main() try {
    using namespace d2d::rules;
    for (const auto& [low, frames_op, dropped, mode, on_frames, next, rounds, after] : kOpenCases) {
        Rng objects{ std::uint32_t(low) };
        int asked = 0;
        const bool made = dropped != 0;
        const auto step = soul_opened(objects, int(frames_op), [&] { ++asked; return made; });
        assert(step.mode == mode && step.on_frames == on_frames && step.next_frames == next && asked == rounds && objects.low == std::uint32_t(after));
    }
    for (const auto& [mode, burns, frames_s1, dropped, to_mode, next, burned, rounds, after] : kEventCases) {
        auto count = std::uint8_t(burns);
        int fires = 0, asked = 0;
        const bool made = dropped != 0;
        const auto step = soul_event(int(mode), count, int(frames_s1), [&] { ++fires; }, [&] { ++asked; return made; });
        assert(step.mode == to_mode && step.next_frames == next && fires == burned && asked == rounds && count == after);
    }
    for (const auto& [frames_op, parm1, mode, on_frames, next] : kStashCases) {
        const auto step = stash_opened(int(frames_op), int(parm1));
        assert(step.mode == mode && step.on_frames == on_frames && step.next_frames == next);
    }
    for (const auto& [low, parm7, raised, after] : kUrnCases) {
        Rng objects{ std::uint32_t(low) };
        const bool raises = urn_raises(objects, int(parm7));
        assert(raises == (raised != 0) && objects.low == std::uint32_t(after));
    }
    std::printf("OK: %zu souls opened, %zu soul events, %zu stashes, %zu urns as game.exe's\n", std::size(kOpenCases), std::size(kEventCases), std::size(kStashCases), std::size(kUrnCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_clickables: %s\n", error.what());
    return 1;
}
