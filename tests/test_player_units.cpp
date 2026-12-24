// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game dt1 palette font dc6 dcc cof
// test-includes: apps/d2d
// is_player_unit (render/world_view.hpp): the units whose cell decides which
// walls fade and where roofs open. game.exe tests its own player's cell
// (FUN_004ddb70: DAT_007c8a08 / DAT_007c8a10); a monster with OverlayHeight 2
// shares a player's overlay_class 1 but isn't one.
#include "common.hpp"
#include "render/world_view.hpp"

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    using d2d::client::Unit;
    auto unit = [](int npc, int overlay_class) {
        Unit made;
        made.npc = npc;
        made.overlay_class = overlay_class;
        return made;
    };
    assert(d2d::client::is_player_unit(unit(-1, 1)));                       // our own player
    assert(d2d::client::is_player_unit(unit(-4000, 1)));                    // another player (-4000 - i)
    assert(d2d::client::is_player_unit(unit(-4003, 1)));
    assert(!d2d::client::is_player_unit(unit(-10, 1)));                     // a monster (-10 - i) with OverlayHeight 2
    assert(!d2d::client::is_player_unit(unit(-25, 1)));
    assert(!d2d::client::is_player_unit(unit(3, 1)));                       // a level NPC
    assert(!d2d::client::is_player_unit(unit(d2d::client::kOwnPetNpc, 1)));    // a pet
    assert(!d2d::client::is_player_unit(unit(d2d::client::kPartyPetNpc, 1)));
    assert(!d2d::client::is_player_unit(unit(-1, 0)));                      // a missile (npc -1, no overlay class)
    std::puts("test_player_units: ok");
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_player_units: %s\n", error.what());
    return 1;
}
