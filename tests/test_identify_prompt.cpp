// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: font palette dc6 game picture
// test-includes: apps/d2d
// test-sources: apps/d2d/input/pad_glyph.cpp apps/d2d/render/canvas.cpp apps/d2d/render/draw_list.cpp
#include "input/gamepad_map.hpp"
#include "input/pad_glyph.hpp"
#include "items/identify_prompt.hpp"

#include <cassert>
#include <cstdio>
#include <exception>
#include <string>

/** Verify the actual Identify prompt for default, remapped, unbound and invalid-target cases. */
int main() try {
    using namespace d2d::client;
    pad::Bindings bindings;
    assert(pad::plain(pad::Family::Xbox, identify_prompt(bindings, true)) == "A / RS Identify item    B Cancel");
    bindings[pad::Action::UseItem] = { pad::Bindings::kNone, pad::Button::West };
    assert(pad::plain(pad::Family::Xbox, identify_prompt(bindings, true)) == "A / X Identify item    B Cancel");
    assert(pad::plain(pad::Family::PlayStation, identify_prompt(bindings, true)) == "Cross / Square Identify item    Circle Cancel");
    assert(pad::plain(pad::Family::Xbox, identify_prompt(bindings, false)) == "Choose an unidentified item    B Cancel");
    bindings[pad::Action::Primary] = { pad::Bindings::kNone, pad::Bindings::kNone };
    assert(pad::plain(pad::Family::Xbox, identify_prompt(bindings, true)) == "X Identify item    B Cancel");
    bindings[pad::Action::Primary] = bindings[pad::Action::UseItem];
    assert(pad::plain(pad::Family::Xbox, identify_prompt(bindings, true)) == "X Identify item    B Cancel");
    bindings[pad::Action::Primary] = bindings[pad::Action::UseItem] = bindings[pad::Action::Back] =
        { pad::Bindings::kNone, pad::Bindings::kNone };
    assert(pad::plain(pad::Family::Xbox, identify_prompt(bindings, true)) == "Identify item");
    assert(identify_prompt(bindings, false).find('-') == std::string::npos);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_identify_prompt: %s\n", error.what());
    return 1;
}
