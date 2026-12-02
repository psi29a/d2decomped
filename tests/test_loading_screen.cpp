// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The act change's loading screen (FUN_00456550, FUN_004565e0): its DC6 by language, its frame's
// bottom left at the screen's middle less 0x80 across and plus 0x80 down.
#include <loading_screen.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    assert(d2d::rules::loading_screen_path(0) == R"(data\global\ui\Loading\Loadingscreen.dc6)");
    assert(d2d::rules::loading_screen_path(1) == R"(data\local\ui\LoadingScreen.dc6)");
    constexpr auto spot = d2d::rules::loading_screen_spot(800, 600);
    static_assert(spot[0] == 272 && spot[1] == 428);
    assert(d2d::rules::loading_screen_spot(640, 480)[0] == 192 && d2d::rules::loading_screen_spot(640, 480)[1] == 368);
    std::printf("test_loading_screen: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_loading_screen: %s\n", error.what());
    return 1;
}
