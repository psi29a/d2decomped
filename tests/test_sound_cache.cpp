// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// Which sounds stay unpacked for their next play (apps/d2d/audio/sound_cache.hpp).
#include "audio/sound_cache.hpp"

#include <cassert>
#include <cstdio>
#include <exception>
#include <memory>

int main() try {
    d2d::client::SoundCache<int> cache(80);
    for (int index = 0; index < 8; ++index) cache.keep(index, std::make_shared<const int>(index * 10), 10);
    for (int index = 0; index < 8; ++index) assert(cache.find(index) && *cache.find(index) == index * 10);
    assert(cache.find(0));                                     // played last
    cache.keep(8, std::make_shared<const int>(80), 10);
    assert(cache.find(0) && !cache.find(1) && cache.find(2) && cache.find(8));   // 1 had waited longest
    cache.keep(9, std::make_shared<const int>(90), 11);        // over an eighth
    assert(!cache.find(9) && cache.find(2));
    const auto playing = cache.find(3);
    for (int index = 20; index < 30; ++index) cache.keep(index, std::make_shared<const int>(index), 10);
    assert(!cache.find(3) && *playing == 30);                  // dropped, but not from under a player
    std::puts("OK");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_sound_cache: %s\n", error.what());
    return 1;
}
