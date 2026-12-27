// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// When a state's overlay1 / 2 start after its castoverlay (FUN_004d9920), against game.exe's own tick
// FUN_00470c30 (tools/emu/plrskills.py writes the cases): rules::overlay_once_ms.
#include <overlays.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::rules;

int main() try {
    struct Wait { int frames, rate; std::uint32_t ms; };
    static constexpr Wait waits[]{
#include "plrskills_tick_cases.inc"
    };
    for (const auto& sample : waits) assert(overlay_once_ms(sample.rate, sample.frames) == sample.ms);
    std::printf("ok\n");
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
