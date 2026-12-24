// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// An object's name by its state, in FUN_00464a60's order: a door, a shrine, a locked chest, its own Name.
#include <object_label.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>

int main() try {
    using d2d::rules::object_label_string;
    constexpr int kDoor[] = { 0xc99, 0xc9b, 0xc9b, 0xc9b, 0xc9c, 0xc9c, 0xc9d, 0xc9b };
    for (std::size_t mode = 0; mode < 8; ++mode) assert(object_label_string({ .door = true, .shrine = true, .locked = true, .shrine_row = 1 }, int(mode)) == kDoor[mode]);
    assert(object_label_string({ .shrine = true, .locked = true, .shrine_row = 2 }, 0) == 0x2a3b);
    assert(object_label_string({ .locked = true }, 0) == 0xcbe && object_label_string({}, 0) == 0);
    std::puts("test_object_label: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_object_label: %s\n", error.what());
    return 1;
}
