// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: net
// The bytes of a joined game's points and scroll picks, as FUN_004785b0 and FUN_004786a0 lay them.
#include <d2gs/c2s.hpp>
#include <d2gs/wire.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    using d2d::net::d2gs::Bytes;
    namespace c2s = d2d::net::d2gs::c2s;
    assert((c2s::stat_points(3, 1) == Bytes{ 0x3a, 3, 0 }) && (c2s::stat_points(0, 32) == Bytes{ 0x3a, 0, 31 }));
    assert((c2s::skill_point(0x0121) == Bytes{ 0x3b, 0x21, 0x01 }));
    assert((c2s::identify_with(0x01020304, 5) == Bytes{ 0x27, 4, 3, 2, 1, 5, 0, 0, 0 }));
    std::puts("test_c2s_points: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_c2s_points: %s\n", error.what());
    return 1;
}
