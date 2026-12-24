// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The NPCs that never get a menu (FUN_004b1a10), over every class.
#include <npc_menu.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    constexpr std::array kSilent{ 0x92, 0xfb, 0x10a, 0x14b, 0x179, 0x17a, 0x196, 0x198, 0x209, 0x20f, 0x219, 0x21a, 0x21b };
    for (int hc_idx = 0; hc_idx < 0x300; ++hc_idx) assert(d2d::game::npc_has_no_menu(hc_idx) == (std::ranges::find(kSilent, hc_idx) != kSilent.end()));
    std::puts("test_npc_no_menu: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_npc_no_menu: %s\n", error.what());
    return 1;
}
