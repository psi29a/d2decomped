// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The light of each layer of a unit under the cursor (FUN_00470ec0, 0x47133b..0x4713d0): rules::CursorLight.
// Values as game.exe's, tools/emu/cursor_layer_light.py. No game data.
#include <layer_effect.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using d2d::rules::CursorLight;

int main() try {
    CursorLight hovered{ 40, true };
    assert(hovered.layer(true) == 40);     // an ethereal weapon first: see-through, not brightened
    assert(hovered.layer(false) == 80);    // the body doubles
    assert(hovered.layer(true) == 80);     // the doubled light carries to a later see-through layer
    assert(hovered.layer(false) == 160);   // and doubles again
    assert(hovered.layer(false) == 255);
    CursorLight dark{ 10, true };
    assert(dark.layer(false) == 0x40);     // held to 0x40
    CursorLight plain{ 40, false };
    assert(plain.layer(false) == 40 && plain.layer(false) == 40);
    std::puts("OK: a unit under the cursor brightens a layer at a time (FUN_00470ec0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_cursor_light: %s\n", error.what());
    return 1;
}
