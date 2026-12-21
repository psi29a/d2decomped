// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// The endgame screen's layout (FUN_0044e770): classic's two halves and
// LoD's twelve endgame2 cels at 800x600 (0x44f713: FUN_0044ba20(2)), and
// the baselines FUN_0044d3e0 / FUN_0044e5a0 draw at (0x44d43e, 0x44d4a3).
#include <frontend/title_rules.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    using d2d::client::endgame_baselines;
    using d2d::client::endgame_cel;
    using d2d::client::endgame_cels;
    assert(endgame_cels(false) == 8 && endgame_cels(true) == 12);
    // LoD: x 0, 256, 512, 768 on bottoms 256, 512, 600.
    assert(endgame_cel(true, 0, 800, 600).left == 0 && endgame_cel(true, 0, 800, 600).bottom == 256);
    assert(endgame_cel(true, 3, 800, 600).left == 768 && endgame_cel(true, 3, 800, 600).bottom == 256);
    assert(endgame_cel(true, 6, 800, 600).left == 512 && endgame_cel(true, 6, 800, 600).bottom == 512);
    assert(endgame_cel(true, 11, 800, 600).left == 768 && endgame_cel(true, 11, 800, 600).bottom == 600);
    // Classic: the halves at (0, 256) (0, H-1) / (W/2, 256) (W/2, H).
    assert(endgame_cel(false, 2, 800, 600).left == 0 && endgame_cel(false, 2, 800, 600).bottom == 599);
    assert(endgame_cel(false, 7, 800, 600).left == 656 && endgame_cel(false, 7, 800, 600).bottom == 600);
    // Baselines: LoD 100 / no 0x13eb / 187 / 272 / 357; classic 62 / 107 / 187 / 232 / 277.
    constexpr auto lod = endgame_baselines(true);
    constexpr auto classic = endgame_baselines(false);
    static_assert(lod.heading == 100 && lod.second == 0 && lod.name == 187 && lod.known_as == 272 && lod.title == 357);
    static_assert(classic.heading == 62 && classic.second == 107 && classic.name == 187 && classic.known_as == 232 && classic.title == 277);
    std::puts("endgame layout: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
