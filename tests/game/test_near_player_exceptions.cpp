// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// test-includes: apps/d2d
// FUN_00466870 accepts FUN_00464f70's same-party TargetAlly exception and
// FUN_00464ec0's own-pet TargetPet exception after FUN_00465c60 refuses; a
// pet goes through FUN_00465c60 as its owner outside town.
#include "session/near_players.hpp"

#include <search_enemy.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    assert(d2d::client::near_player_hit(false, true));
    assert(!d2d::client::near_player_hit(false, false));
    const d2d::rules::NearUnit allied{
        0, 52, 52, 1, false, d2d::client::near_player_hit(false, true), false
    };
    const d2d::rules::NearUnit dead_allied{
        0, 52, 52, 0, false, d2d::client::near_player_hit(false, true), false
    };
    assert(d2d::rules::near_found(allied, false, false, false, false, 52, 52));
    assert(!d2d::rules::near_found(dead_allied, false, false, false, false, 52, 52));

    using d2d::client::pet_hit;
    using d2d::client::pet_interact;
    // FUN_00465c60's pet arm. In town: only ours, under a TargetPet hand (its FUN_00464ec0 call).
    assert(pet_interact(true, true, false, true) && !pet_interact(true, true, false, false));
    assert(!pet_interact(true, false, true, true));                 // another's, even its owner hostile
    // Elsewhere the owner stands in: ours never (the same owner), another's by the hostile flag.
    assert(!pet_interact(false, true, false, true) && !pet_interact(false, true, true, false));
    assert(pet_interact(false, false, true, false) && !pet_interact(false, false, false, false));
    // FUN_00464ec0: our pet under a TargetPet hand; FUN_00464f70: a TargetAlly hand, the owner in our party.
    assert(pet_hit(false, true, false, true, false, false));
    assert(!pet_hit(false, false, false, true, false, true));
    assert(pet_hit(false, false, false, false, true, true));
    assert(!pet_hit(false, false, false, false, true, false));
    assert(pet_hit(false, true, false, false, true, true) && !pet_hit(false, true, false, false, true, false));   // ours: we in a party
    assert(pet_hit(true, false, false, false, true, true));        // in town too
    std::puts("OK: a pet's interact, TargetAlly and TargetPet match FUN_00465c60 / FUN_00464f70 / FUN_00464ec0");
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_near_player_exceptions: %s\n", error.what());
    return 1;
}
