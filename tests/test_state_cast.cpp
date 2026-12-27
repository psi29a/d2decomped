// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A state's castoverlay and when its overlay1 / 2 start, against game.exe's own run (tools/emu/plrskills.py
// writes the cases): FUN_004d9920 (rules::state_cast_row) and the tick FUN_00470c30 (rules::overlay_once_ms).
#include <overlays.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::rules;

// Each frozen case against d2d's rule.
int main() try {
    struct Cast { int one, two, cast, aura, other_aura, played; };
    static constexpr Cast casts[]{
#include "plrskills_cases.inc"
    };
    for (const auto& sample : casts) {
        const std::array<int, 5> rows{ sample.one, sample.two, -1, -1, sample.cast };
        assert(state_cast_row(rows, sample.aura != 0, sample.other_aura != 0) == sample.played);
    }
    struct Wait { int frames, rate; std::uint32_t wait_ms; };
    static constexpr Wait waits[]{
#include "plrskills_tick_cases.inc"
    };
    for (const auto& sample : waits) assert(overlay_once_ms(sample.rate, sample.frames) == sample.wait_ms);
    std::printf("ok\n");
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
