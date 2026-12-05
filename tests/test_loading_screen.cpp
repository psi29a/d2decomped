// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The act change's loading screen (FUN_00456550, FUN_004565e0): its DC6 by language, its palette, its frame's
// bottom left at the screen's middle less 0x80 across and plus 0x80 down; the next input stage held
// even when the draw comes first (0x7a061c clear: FUN_0044efa0 skips FUN_00481600).
#include <loading_screen.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    assert(d2d::rules::loading_screen_path(0) == R"(data\global\ui\Loading\Loadingscreen.dc6)");
    assert(d2d::rules::loading_screen_path(1) == R"(data\local\ui\LoadingScreen.dc6)");
    static_assert(d2d::rules::kLoadingPalettePath == R"(data\global\palette\Loading\pal.dat)");   // FUN_00454740, any language
    constexpr auto spot = d2d::rules::loading_screen_spot(800, 600);
    static_assert(spot[0] == 272 && spot[1] == 428);
    assert(d2d::rules::loading_screen_spot(640, 480)[0] == 192 && d2d::rules::loading_screen_spot(640, 480)[1] == 368);
    // The frame after an act change: the walk's input stage comes before the change's event, the draw after
    // it; the next walk's input stage is still held, once.
    d2d::rules::ActLoad load;
    const bool held_before = load.take_input();
    assert(!held_before);
    load.changed();
    const bool drawn = load.take_draw();
    const bool drawn_again = load.take_draw();
    assert(drawn && !drawn_again);
    const bool held = load.take_input();
    const bool held_again = load.take_input();
    assert(held && !held_again);
    std::printf("test_loading_screen: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_loading_screen: %s\n", error.what());
    return 1;
}
