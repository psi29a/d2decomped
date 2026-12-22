// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The in-game screen's size (rules/ui/screen_size.hpp): the registry's Resolution to the renderer's index
// (FUN_0047f1d0), the index to the HUD's width and height (FUN_0044ba20), the panels' offset and the control
// panel's cels at each.
#include <screen_size.hpp>

#include <array>
#include <cstdio>
#include <exception>

int main() try {
    using d2d::rules::ScreenSize;
    static_assert(d2d::rules::resolution_index(0) == 0);
    static_assert(d2d::rules::resolution_index(1) == 2);   // also a missing value
    static_assert(d2d::rules::resolution_index(7) == 2);
    constexpr ScreenSize kLarge{ 800, 600, true }, kSmall{ 640, 480, false };
    static_assert(d2d::rules::screen_for_resolution(0, kLarge) == kSmall);
    static_assert(d2d::rules::screen_for_resolution(2, kSmall) == kLarge);
    static_assert(d2d::rules::screen_for_resolution(1, kSmall) == kSmall);   // 1 and 3 leave the size
    static_assert(d2d::rules::screen_for_resolution(3, kLarge) == kLarge);
    static_assert(ScreenSize{} == kLarge);
    static_assert(d2d::rules::panel_offset(kLarge) == std::array<int, 2>{ 0x50, 0x3c });   // d2d_panel_draw_order
    static_assert(d2d::rules::panel_offset(kSmall) == std::array<int, 2>{ 0, 0 });
    constexpr auto kBar = d2d::rules::control_panel_cels(kLarge), kSmallBar = d2d::rules::control_panel_cels(kSmall);
    static_assert(kBar.count == 6 && kBar.x == std::array<int, 6>{ 0, 165, 293, 421, 549, 683 });   // FUN_004983d0
    static_assert(kSmallBar.count == 5 && kSmallBar.x[1] == 165 && kSmallBar.x[2] == 293 && kSmallBar.x[3] == 421 && kSmallBar.x[4] == 523);
    std::printf("screen size: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
