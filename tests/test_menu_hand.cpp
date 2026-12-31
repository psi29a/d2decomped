// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: palette dc6
// test-includes: apps/d2d
// Where the menus draw their cursor, against game.exe's FUN_004f97e0 (tools/emu/menu_hand.py into
// menu_hand_cases.inc), and the same place through the OS cursor's hot spot.
#include "frontend/menu_hand.hpp"
#include "input/hw_cursor.hpp"

#include <dc6.hpp>
#include <palette.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>

namespace {

struct Case { int shown, mouse_x, mouse_y, drawn, x, y; };
constexpr Case kGame[] = {
#include "menu_hand_cases.inc"
};

}  // namespace

int main() try {
    using d2d::client::menu_hand;
    using d2d::client::MenuHand;
    for (const auto& game : kGame)
        assert((menu_hand(game.shown != 0, game.mouse_x, game.mouse_y) == MenuHand{ game.drawn != 0, game.x, game.y }));

    // The OS cursor: the hot spot a row under the bottom one, that row clear, the picture the same.
    d2d::palette::Palette::set_ramp(100, 100);
    std::array<d2d::palette::Rgba, 256> colours{};
    colours[7] = { 10, 20, 30, 255 };
    const d2d::palette::Palette pal{ colours };
    d2d::dc6::Frame frame;
    frame.width = 2;
    frame.height = 2;
    frame.pixels = { 7, 7, 7, 7 };
    using d2d::client::cursor_image;
    using d2d::client::CursorScaleMode;
    for (const int scale : { 1, 2, 3 }) {
        const auto plain = cursor_image(frame, pal, float(scale));
        const auto raised = cursor_image(frame, pal, float(scale), CursorScaleMode::nearest, 1);
        assert(raised.width == plain.width && raised.height == plain.height + scale);
        assert(raised.hot_x == plain.hot_x && raised.hot_y == plain.hot_y + scale);
        for (std::size_t byte = 0; byte < raised.rgba.size(); ++byte)
            assert(raised.rgba[byte] == (byte < plain.rgba.size() ? plain.rgba[byte] : 0));
    }
    std::puts("test_menu_hand: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_menu_hand: %s\n", error.what());
    return 1;
}
