// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The skill tree's tab strip under the mouse (FUN_004ab310): each open tab, each band's edges.
#include <skill_tree_hover.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

namespace {

int named(int open_tab, int from_right, int from_foot) {
    const auto hover = d2d::rules::skill_tab_hover(open_tab, from_right, from_foot);
    return hover ? hover->string : 0;
}

}  // namespace

int main() try {
    assert(named(1, 0, -0x174) == 0x1080 && named(1, 0, -0x175) == 0);
    assert(named(1, 0, -0x109) == 0x1080 && named(1, 0, -0x108) == 0x1081 && named(1, 0, -0x9c) == 0x1081 && named(1, 0, -0x9b) == 0);
    assert(named(2, 0, -0x108) == 0x1080 && named(2, 0, -0x107) == 0 && named(2, 0, -0x9d) == 0 && named(2, 0, -0x9c) == 0x1082);
    assert(named(3, 0, -0x109) == 0 && named(3, 0, -0x9c) == 0x1081 && named(3, 0, -0x9b) == 0x1082 && named(3, 0, -0x30) == 0x1082 && named(3, 0, -0x2f) == 0);
    assert(named(1, -0x59, -0x100) != 0 && named(1, -0x5a, -0x100) == 0 && named(1, 1, -0x100) != 0 && named(1, 2, -0x100) == 0);
    assert(d2d::rules::skill_tab_hover(3, 0, -0x50)->band_top == -0x9c);
    std::puts("test_skill_tree_hover: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_skill_tree_hover: %s\n", error.what());
    return 1;
}
