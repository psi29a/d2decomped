// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The client's nova ring (FUN_004c70d0, its own tables 0x6dacc0 / 0x6dabc0)
// goes the server's 64 ways: rules::kNovaRing against stock 1.14d's own, run
// by tools/emu/client_nova_ring.py. No game data needed at runtime.
#include <missiles.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>

namespace {
constexpr std::array<int, 2> kClientRing[] = {
#include "client_nova_ring_cases.inc"
};
}  // namespace

// kNovaRing way by way against FUN_004c70d0's frozen aims.
int main() try {
    static_assert(std::size(kClientRing) == d2d::rules::kNovaRing.size());
    for (std::size_t way = 0; way < d2d::rules::kNovaRing.size(); ++way) assert(d2d::rules::kNovaRing[way] == kClientRing[way]);
    std::printf("OK: the client's nova ring is kNovaRing\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_client_nova_ring: %s\n", error.what());
    return 1;
}
