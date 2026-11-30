// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A pet when its owner is moved (FUN_005754b0 by its PetType row's flag
// byte: bit 0 warp, bit 1 range, FUN_00575380 at 0x640 squared subtiles).
// Stock PetType.txt: warp for the summons, range for assassintrap, pettrap
// and hydra, neither for dopplezon (the Decoy).

#include <skills.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    using d2d::rules::PetMove;
    using d2d::rules::relocated_pet;
    assert(relocated_pet(true, false, false, 1 << 20) == PetMove::follow);   // a skeleton: along, wherever it was
    assert(relocated_pet(false, true, true, 0x640) == PetMove::stay);        // a trap 40 subtiles off: kept
    assert(relocated_pet(false, true, true, 0x641) == PetMove::drop);        // one subtile² more: gone
    assert(relocated_pet(false, true, false, 0) == PetMove::drop);           // left on another level
    assert(relocated_pet(false, false, true, 0) == PetMove::drop);           // the Decoy: always freed
    std::printf("OK: pets follow, stay or go by their PetType as game.exe moves them\n");
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pet_relocate: %s\n", error.what());
    return 1;
}
