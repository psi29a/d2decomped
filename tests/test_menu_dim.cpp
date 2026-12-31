// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game palette font dc6 picture
// test-sources: apps/d2d/render/canvas.cpp apps/d2d/render/draw_list.cpp
// test-includes: apps/d2d
// A menu's box halves the screen behind it but its last column and row, as game.exe's menu frame does
// (tools/emu/menu_dim.py into menu_dim_cases.inc).
#include "common.hpp"
#include "frontend/menu_dim.hpp"
#include "render/canvas.hpp"

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <vector>

namespace {

struct Case { int width, height, left, top, right, bottom; };
constexpr Case kGame[] = {
#include "menu_dim_cases.inc"
};

}  // namespace

int main() try {
    for (const auto& game : kGame) {
        const auto dim = d2d::client::menu_dim(game.width, game.height);
        assert(dim.left == game.left && dim.top == game.top && dim.right == game.right && dim.bottom == game.bottom);
    }
    using d2d::client::kScreenHeight;
    using d2d::client::kScreenWidth;
    const auto& game = kGame[0];
    assert(game.width == int(kScreenWidth) && game.height == int(kScreenHeight));
    std::vector<std::uint8_t> frame(std::size_t(kScreenWidth) * kScreenHeight * 4, 200);
    const auto dim = d2d::client::menu_dim(game.width, game.height);
    d2d::client::Canvas(frame).darken(dim.left, dim.top, dim.right, dim.bottom, 1, 2);
    for (int y = 0; y < game.height; ++y)
        for (int x = 0; x < game.width; ++x) {
            const bool halved = x >= game.left && x < game.right && y >= game.top && y < game.bottom;
            assert(frame[(std::size_t(y) * kScreenWidth + std::size_t(x)) * 4] == (halved ? 100 : 200));
        }
    std::puts("test_menu_dim: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_menu_dim: %s\n", error.what());
    return 1;
}
