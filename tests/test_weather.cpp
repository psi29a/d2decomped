// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The rain's cycle and drops against game.exe's numbers.
#include <rules.hpp>
#include <weather.hpp>

#include <algorithm>
#include <bit>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <utility>

using namespace d2d::rules;

int main() try {
    Rain rain;
    rain.splash_frames = { 1, 1, 6, 6 };
    Rng rng(12345);
    // The first tick starts it rising: 250..499 ticks toward 32..255 drops.
    rain.tick(rng, 800, 600, 0, 0, 0);
    assert(rain.state == 1 && rain.length >= 250 && rain.length < 500);
    assert(rain.target >= 32 && rain.target < 256 && rain.wind >= 0x5c && rain.wind < 0x5c + 0x47);
    int most = 0, full_at = -1;
    for (int tick = 1; tick < 30000 && rain.state != 3; ++tick) {
        rain.tick(rng, 800, 600, 0, 0, 0);
        most = std::max(most, int(rain.drops.size()));
        if (rain.state == 2 && full_at < 0) full_at = tick;
        for (const auto& drop : rain.drops) {
            assert(drop.x >= 0 && drop.x < 800 && drop.bottom >= 40 && drop.bottom < 553);
            assert(drop.len >= 4 && drop.len <= 12 && (drop.landed || (drop.speed >= 15 && drop.speed <= 30)));
            assert(drop.y <= drop.bottom + 40);
        }
    }
    assert(full_at > 0 && full_at < 500 && rain.state == 3 && most == rain.target);
    // Falling, then clear: no drops left once they've landed.
    for (int tick = 0; tick < 400; ++tick) rain.tick(rng, 800, 600, 0, 0, 2);
    assert(rain.state == 0 && rain.density == 0 && rain.drops.empty());
    // Splashes land in a tile at most one width right of its top corner, and play out.
    rain.density = 1000;
    rain.clock = 4;
    rain.floors(false);                                  // a splash pass: 3 frames on, volume x 1000 in 1000
    assert(rain.splash_pass && !rain.bubble_pass && rain.threshold == 3906);
    for (int k = 0; k < 20; ++k) rain.floor(rng, 100, 100);
    assert(rain.splashes.size() == 20);
    for (const auto& splash : rain.splashes) assert(splash.x >= 100 && splash.x < 260 && splash.y >= 100 && splash.y < 180 && (splash.kind == 2 || splash.kind == 3));
    // Centred (deviations.md #14): inside the diamond's row, |dx| within
    // its half-width, top corner at (100, 100); the same draws otherwise.
    auto centred = rain, plain = rain;
    centred.centre = true;
    auto centred_rng = rng, plain_rng = rng;
    for (int k = 0; k < 200; ++k) { centred.floor(centred_rng, 100, 100); plain.floor(plain_rng, 100, 100); }
    assert(centred.splashes.size() == plain.splashes.size() && centred_rng.next() == plain_rng.next());
    for (std::size_t k = 20; k < centred.splashes.size(); ++k) {
        const auto& splash = centred.splashes[k];
        const int row = splash.y - 100, half_width = 80 - 2 * std::abs(row - 40);
        assert(splash.x - 100 >= -half_width && splash.x - 100 < std::max(half_width, 1) && splash.x == plain.splashes[k].x - half_width);   // row 0: no width, its corner
    }
    rain.density = 0;
    for (int tick = 0; tick < 13; ++tick) rain.tick(rng, 800, 600, 0, 0, 0);
    assert(rain.splashes.empty());
    // The next pass in the same frame takes none; in a Mud level a bubble
    // pass comes 25 frames on, a roll under 100 in 1000 bubbling.
    rain.floors(true);
    assert(!rain.splash_pass && !rain.bubble_pass);
    rain.clock = 26;
    rain.floors(true);
    assert(rain.bubble_pass && !rain.splash_pass);
    rain.bubble_frames = { 1, 1, 8, 1 };
    for (int k = 0; k < 400; ++k) rain.floor(rng, 100, 100);
    assert(rain.splashes.empty() && !rain.bubbles.empty() && rain.bubbles.size() < 80);
    for (const auto& bubble : rain.bubbles) assert(bubble.kind == 2 && bubble.y >= 70 && bubble.y < 150);
    for (int tick = 0; tick < 17; ++tick) rain.tick_bubbles(0, 0);
    assert(rain.bubbles.empty());
    // The pools (FUN_00472320): 512 splashes and 128 bubbles. A full pool
    // takes no more and rolls only the floor's rand(1000) (tools/emu/weather_pools.py).
    auto full = std::move(rain);
    full.splash_pass = full.bubble_pass = true;
    full.threshold = 1000;
    for (int k = 0; k < 3000; ++k) full.floor(rng, 100, 100);
    assert(full.splashes.size() == Rain::kSplashPool && full.bubbles.size() == Rain::kBubblePool);
    auto after = rng, expect = rng;
    full.floor(after, 100, 100);
    expect(1000);
    assert(full.splashes.size() == Rain::kSplashPool && after.low == expect.low && after.high == expect.high);

    // Act 5's snow (FUN_004726f0 / FUN_00472400): joined in the Ancients'
    // Way (120) it snows held full (256 flakes at first), a size bigger, the wind
    // 28..55 easing a step a tick; it stays full.
    Rain snow;
    Rng snow_rng(777);
    snow.join(snow_rng, 120, 4);
    assert(snow.snow && snow.big && snow.held && snow.state == 2 && snow.density == 256 && snow.wind == 0x1c);
    for (int tick = 0; tick < 5000; ++tick) {
        const int was = snow.wind;
        snow.tick(snow_rng, 800, 600, 0, 0, 0, 120, 4);
        assert(snow.state == 2 && std::abs(snow.wind - was) <= 1 && snow.wind >= 0x1c && snow.wind < 0x38);
    }
    // The first tick's countdown runs out: the held cycle refuses falling,
    // but falling's density is taken once (FUN_00473e50): just under 256.
    assert(int(snow.drops.size()) == snow.density && snow.density >= 250 && snow.density < 256);
    for (const auto& flake : snow.drops) assert(flake.size >= 1 && flake.size <= 7 && (flake.landed || (flake.speed >= 8 && flake.speed <= 36)));
    // The Frigid Highlands (111) snow when joined, rain once the player's
    // reassigned out of Act 5; a change clears the drops.
    Rain highlands;
    highlands.join(snow_rng, 111, 4);
    assert(highlands.snow && !highlands.big && !highlands.held);
    highlands.drops.resize(3);
    highlands.reassign(snow_rng, 1, 0);
    assert(!highlands.snow && highlands.drops.empty());
    // A flake's grey: its shape's index, halved at dusk, a quarter at night.
    assert(flake_tone(0, 7) == 10 && flake_tone(1, 7) == 5 && flake_tone(2, 7) == 2 && snow_rgb(0)[0] == 120 && snow_rgb(11)[0] == 193);
    // The sine table's 512 floats, bit for bit (0x707800): their FNV-1a 64, low byte first.
    std::uint64_t hash = 0xcbf29ce484222325u;
    for (int angle = 0; angle < 512; ++angle) {
        const auto bits = std::bit_cast<std::uint32_t>(sin512(angle));
        for (int byte = 0; byte < 4; ++byte) hash = (hash ^ (bits >> (8 * byte) & 0xff)) * 0x100000001b3u;
    }
    assert(hash == 0x6e79a78896a3e88bu && std::bit_cast<std::uint32_t>(sin512(511)) == 0xbc490dd5u && cos512(0) == 1.f);
    std::puts("test_weather: ok");
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_weather: %s\n", error.what());
    return 1;
}
