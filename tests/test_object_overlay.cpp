// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The overlays objects wear, by id and mode (FUN_004bc8d0).
#include <object_overlay.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <initializer_list>

int main() try {
    using d2d::rules::object_overlay;
    assert(object_overlay(152, 0) == 0xb6 && object_overlay(152, 2) == 0xb6);
    assert(object_overlay(149, 0) == -1 && object_overlay(149, 1) == 0xb6 && object_overlay(149, 2) == -1);
    for (const int chest : { 354, 355, 356, 397, 405, 406, 407, 455 }) assert(object_overlay(chest, 0) == 0x47 && object_overlay(chest, 2) == -1);
    assert(object_overlay(357, 0) == -1 && object_overlay(1, 0) == -1);
    std::puts("test_object_overlay: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_object_overlay: %s\n", error.what());
    return 1;
}
