// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A monster mode's clock (FUN_005539b0): the ticks to its action and its end at a rate, as
// tools/emu/mode_end.py ran game.exe on made-up records (tests/mode_end_cases.inc), against
// rules::mode_action_tick and rules::mode_end_tick.

#include <combat.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <iterator>
#include <optional>

namespace {
// `frames action rate action_tick end_tick`, action and its tick -1 for none.
constexpr const char* kCases[] = {
#include "mode_end_cases.inc"
};
}   // namespace

int main() try {
    static_assert(std::size(kCases) == 4000);
    int dropped = 0;
    for (const char* line : kCases) {
        int frames = 0, action = 0, rate = 0, action_tick = 0, end_tick = 0;
        const int read = std::sscanf(line, "%d %d %d %d %d", &frames, &action, &rate, &action_tick, &end_tick);
        assert(read == 5);
        const auto tick = d2d::rules::mode_action_tick(action, frames, rate);
        if (d2d::rules::mode_end_tick(frames, rate) != end_tick || tick.value_or(-1) != action_tick) {
            std::fprintf(stderr, "mode_end: %s: d2d %d %d\n", line, tick.value_or(-1), d2d::rules::mode_end_tick(frames, rate));
            return 1;
        }
        if (action >= 0 && !tick) ++dropped;
    }
    assert(dropped > 0);   // the cases do reach an action on the end's tick, which game.exe drops
    // Griswold's A1 (GZA1HTH: 16 frames, speed 208) at half rate ends on tick 40; the old
    // millisecond length (49 ms a frame) ended it on tick 40 too, but at rate 41 on 98, not 100.
    assert(d2d::rules::mode_end_tick(16, 104) == 40 && d2d::rules::mode_end_tick(16, 41) == 100);
    std::puts("mode end: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_mode_end: %s\n", error.what());
    return 1;
}
