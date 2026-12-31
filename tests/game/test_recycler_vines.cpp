// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The recycler delay's client do 51 (FUN_004d5dd0): at its age CltParam1 its CltSubMissile1 (the recycler
// vine) where it is and CltParam3 more within CltParam4 subtiles (x, then y, a draw below 2 x CltParam4 + 1
// on its client seed); at age CltParam2 its CltSubMissile2 (the recycler explosion) with the delay's
// ProgSound on it. recycler delay's row: CltParam1 10, CltParam2 23, CltParam3 3, CltParam4 1. Its age is 0 on its first
// frame, the one after it's made (tools/emu/client_missile_lives.py), so each comes a frame past that number.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <missile_flight.hpp>
#include <rules.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <span>
#include <utility>
#include <vector>

using namespace d2d::game;

int main() try {
    GameData::MissileInfo vine;
    vine.name = "recycler vine"; vine.range = 60;
    GameData::MissileInfo blast;
    blast.name = "recycler explosion"; blast.range = 13;
    GameData::MissileInfo delay;
    delay.name = "recycler delay"; delay.clt_do = 51; delay.range = 47; delay.prog_sound = 42;
    delay.clt_params = { 10, 23, 3, 1, 0 };
    delay.clt_sub_info = &vine; delay.clt_sub2_info = &blast;
    Level open;
    open.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    open.walk.assign(40 * 40, 0);
    std::vector<Missile> missiles;
    Missile made{ &delay, 4.f, 4.f, 0, 0, 0, 0, 47 * 40, {} };
    made.visual_only = true;
    missiles.push_back(std::move(made));
    d2d::rules::Rng rng{ 7 };
    std::array<Foe, 1> nobody{};
    const auto count = [&](const GameData::MissileInfo& row) { return std::ranges::count_if(missiles, [&](const Missile& missile) { return missile.info == &row; }); };
    for (std::uint32_t now = 40; now <= 30 * 40; now += 40) {
        missiles_update(open, missiles, std::span<Foe>(nobody.data(), 0), rng, now, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                        [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {});
        if (now < 11 * 40) assert(count(vine) == 0);
        if (now == 11 * 40) {
            assert(count(vine) == 4);
            for (const auto& missile : missiles)
                if (missile.info == &vine) {
                    assert(missile.visual_only && missile.born == now);
                    assert(std::abs(int(std::floor(missile.x * 5)) - 20) <= 1 && std::abs(int(std::floor(missile.y * 5)) - 20) <= 1);
                }
        }
        if (now < 24 * 40) assert(count(blast) == 0);
        if (now == 24 * 40) {
            assert(count(blast) == 1);
            const auto guts = std::ranges::find(missiles, &blast, &Missile::info);
            assert(guts->birth_sound == 42 && guts->visual_only && guts->x == 4.f && guts->y == 4.f);
        }
    }
    std::puts("OK: a recycler delay's vines at its frame 10, its explosion and sound at 23");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_recycler_vines: %s\n", error.what());
    return 1;
}
