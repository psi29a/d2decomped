// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// Native indexed globe composition, scaled and clipped without game assets.
#include "input/touch/orb.hpp"

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <vector>

int main() try {
    using namespace d2d::client::touch;
    const std::array<std::uint8_t, 16> liquid{
        1, 1, 1, 1,
        1, 1, 1, 1,
        1, 1, 1, 1,
        1, 1, 1, 1,
    };
    const std::array<std::uint8_t, 16> preview{
        2, 2, 2, 2,
        2, 2, 2, 2,
        2, 2, 2, 2,
        2, 2, 2, 2,
    };
    const std::array<std::uint8_t, 16> glass{
        3, 0, 0, 0,
        0, 0, 0, 0,
        0, 0, 0, 0,
        0, 0, 0, 3,
    };
    const auto layers = indexed_orb(4, { liquid, 4, 4 }, 2, { preview, 4, 4 }, 3, { glass, 4, 4 });
    assert((layers.whole == std::vector<std::uint8_t>{      // the liquid fills from the bottom, the glass over it
        3, 0, 0, 0,
        0, 0, 0, 0,
        1, 1, 1, 1,
        1, 1, 1, 3,
    }));
    assert((layers.preview == std::vector<std::uint8_t>{    // the rows between the liquid's top and the preview's
        0, 0, 0, 0,
        2, 2, 2, 2,
        0, 0, 0, 0,
        0, 0, 0, 0,
    }));

    // Scaled up, with no preview; and with art missing, nothing.
    const std::array<std::uint8_t, 4> solid{ 1, 4, 1, 4 };
    const std::array<std::uint8_t, 4> clear{};
    const auto twice = indexed_orb(4, { solid, 2, 2 }, 1, {}, 0, { clear, 2, 2 });
    assert(twice.preview.empty());
    assert((twice.whole == std::vector<std::uint8_t>{ 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 4, 4, 1, 1, 4, 4 }));
    assert(indexed_orb(4, { solid, 2, 2 }, 2, {}, 0, {}).whole.empty());
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
