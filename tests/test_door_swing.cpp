// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A door's swing against game.exe's client (door_swing_cases.inc: tools/emu/door_swing.py inc).
#include <door_swing.hpp>

#include <cstdint>
#include <cstdio>
#include <exception>
#include <initializer_list>
#include <iterator>

namespace {

struct Row { int opening, shutting, shutting_start, was, told, step, mode, frame; };
constexpr Row kRows[] = {
#include "door_swing_cases.inc"
};

}  // namespace

int main() try {
    int wrong = 0;
    for (const auto& row : kRows)
        for (const std::uint32_t late : { 0u, 39u }) {
            const auto shown = d2d::rules::door_show(row.told, row.was, std::uint32_t(row.step) * 40 + late, { row.opening, row.shutting, row.shutting_start });
            const int frame = shown.frame < 0 ? 0 : shown.frame;
            if (shown.mode == row.mode && frame == row.frame) continue;
            std::printf("%d/%d frames, %d to %d, frame %d: mode %d frame %d, theirs %d %d\n", row.opening, row.shutting, row.was, row.told, row.step, shown.mode, frame, row.mode, row.frame);
            ++wrong;
        }
    std::printf("test_door_swing: %zu frames, %d differ\n", std::size(kRows), wrong);
    return wrong == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_door_swing: %s\n", error.what());
    return 1;
}
