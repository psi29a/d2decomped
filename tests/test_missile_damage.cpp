// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A missile row without ToHit never misses (FUN_005adf10 0x5ae04c). No game data needed.
#include <combat.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::rules;

int main() try {
    Fighter owner;
    owner.phys_lo = owner.phys_hi = 2560;
    Swing swing;
    swing.missile = true;
    Rng seed{ 1 };
    owner.attack_rating = 1;
    Target armored;
    armored.armor_class = 1'000'000;
    int sure = 0, rolled = 0;
    for (int shot = 0; shot < 200; ++shot) {
        swing.sure_hit = true;
        sure += int(player_blow(owner, armored, 1, seed, swing).hit);
        swing.sure_hit = false;
        rolled += int(player_blow(owner, armored, 1, seed, swing).hit);
    }
    assert(sure == 200 && rolled < 60);
    std::puts("OK");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_missile_damage: %s\n", error.what());
    return 1;
}
