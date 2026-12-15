// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The pad and touch take a warp by sending the move a mouse click on it sends: World::warp_click_spot's
// spot must be one World::warp_clicked takes as on the warp, for any Select box and tile unit.

#include <gamedata.hpp>
#include <level.hpp>
#include <world.hpp>

#include <array>
#include <cstdio>
#include <exception>
#include <stdexcept>

using namespace d2d::game;

int main() try {
    constexpr std::array kBoxes{ std::array{ -80, -120, 160, 120 }, std::array{ 0, 0, 1, 1 }, std::array{ -16, -200, 64, 40 }, std::array{ 40, -60, 30, 90 } };
    constexpr std::array kUnits{ std::array{ 10.1f, 10.1f }, std::array{ 63.7f, 12.2f }, std::array{ 0.f, 140.9f } };
    int checked = 0;
    for (const auto& box : kBoxes)
        for (const auto& unit : kUnits) {
            Level::Warp warp{};
            warp.unit_x = unit[0];
            warp.unit_y = unit[1];
            warp.select = box;
            const auto [spot_x, spot_y] = World::warp_click_spot(warp);
            if (!World::warp_clicked(warp, spot_x, spot_y)) throw std::runtime_error("the click spot is off its Select box");
            if (World::warp_clicked(warp, spot_x + 5.f, spot_y + 5.f)) throw std::runtime_error("a spot 5 cells off is on the Select box");
            ++checked;
        }
    // LvlWarp's 0 x 0 boxes (rows 19, 50, 60, 61, 64, 79, 80) have no click: the pad doesn't aim at them.
    Level::Warp boxless{};
    boxless.select = { -10, -10, 0, 0 };
    if (World::warp_has_click_box(boxless) || !World::warp_has_click_box(Level::Warp{ .select = kBoxes[0] })) throw std::runtime_error("a warp's click box");
    std::printf("OK: warp_click_spot, %d boxes\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_warp_click_spot: %s\n", error.what());
    return 1;
}
