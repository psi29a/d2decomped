// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/touch/sign.cpp
// The filled signs: each has a shape of its own that fits its round stone.
#include "input/touch/sign.hpp"

#include <cassert>
#include <cmath>
#include <cstdio>
#include <exception>
#include <set>
#include <string>
#include <utility>

int main() try {
    using namespace d2d::client::touch;
    std::set<std::string> seen;
    for (int sign = 0; sign < int(Sign::Count); ++sign) {
        const auto shape = sign_shape(Sign(sign));
        std::string picture;
        int filled = 0;
        for (int row = 0; row < 40; ++row)
            for (int column = 0; column < 40; ++column) {
                const float x = (float(column) + .5f) / 40.f, y = (float(row) + .5f) / 40.f;
                const bool inside = in_sign(shape, x, y);
                assert(!inside || std::hypot(x - .5f, y - .5f) < .46f);
                filled += inside ? 1 : 0;
                picture += inside ? '#' : '.';
            }
        assert(filled > 80 && filled < 800);
        seen.insert(std::move(picture));
    }
    assert(int(seen.size()) == int(Sign::Count));
    assert(!in_sign(sign_shape(Sign::Tag), .68f, .50f));     // its hole
    assert(!in_sign(sign_shape(Sign::Door), .49f, .50f) && in_sign(sign_shape(Sign::Door), .40f, .54f));   // between its panes, and one
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_sign: %s\n", error.what());
    return 1;
}
