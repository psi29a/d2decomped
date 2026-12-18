// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// FUN_0056e580 (leave_party): a unit Attract, Conversion, Mind Blast or Revive
// takes leaves its party. Its owner (FUN_0058f0d0) being the unit itself frees
// every member (FUN_0058f260); otherwise it alone leaves (FUN_0058f160). No
// owner found: nothing.

#include <ai.hpp>
#include <ai/units.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <vector>

using namespace d2d::game;

namespace {

std::vector<Monster> party() {
    std::vector<Monster> monsters(4);
    for (int index = 0; index < 4; ++index) monsters[std::size_t(index)].id = 10 + index;
    monsters[0].party_owner = 10;                    // the owner, its own
    monsters[1].party_owner = 10;
    monsters[2].party_owner = 10;
    monsters[3].party_owner = -1;                    // in no party
    return monsters;
}

}  // namespace

int main() try {
    // A member leaves alone: the owner and the other member keep theirs.
    auto monsters = party();
    leave_party(monsters, monsters[1]);
    assert(monsters[1].party_owner == -1);
    assert(monsters[0].party_owner == 10 && monsters[2].party_owner == 10);

    // The owner taken: every member freed, the owner's own kept (FUN_0058f260 empties only its list).
    monsters = party();
    leave_party(monsters, monsters[0]);
    assert(monsters[1].party_owner == -1 && monsters[2].party_owner == -1);
    assert(monsters[0].party_owner == 10);

    // In no party: nothing.
    monsters = party();
    leave_party(monsters, monsters[3]);
    assert(monsters[0].party_owner == 10 && monsters[1].party_owner == 10 && monsters[2].party_owner == 10);

    // An owner no longer among the units (FUN_00552f60 finds none): nothing.
    monsters = party();
    monsters[2].party_owner = 99;
    leave_party(monsters, monsters[2]);
    assert(monsters[2].party_owner == 99);
    std::puts("OK: a taken unit leaves its party (FUN_0056e580)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_leave_party: %s\n", error.what());
    return 1;
}
