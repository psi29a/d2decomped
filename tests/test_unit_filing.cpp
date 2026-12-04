// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-sources: apps/d2d/session/unit_filing.cpp
// test-includes: apps/d2d
// The client's room lists hold players and monsters last arrived first (cursor-units.md "The walk"): a room
// coming into play lists its units oldest first (the server sent them newest first, FUN_0053a8e0); one made
// in a room in play heads it; each frame's sync (FUN_00465070 -> FUN_0064fad0) re-files a unit that changed
// rooms, players before monsters, each table by bucket (id & 0x7f) up and within one the highest id first.
// This does not run ClientSession.
#include "session/unit_filing.hpp"

#include <array>
#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    using Unit = d2d::client::UnitFiling::Unit;
    d2d::client::UnitFiling filing;
    // Room 1 comes into play with monsters 5 (server stamp 1), 6 (stamp 3) and player 2 (stamp 2); room 2 out of play.
    const std::array<Unit, 4> first{ { { 1, 5, 1, 1 }, { 1, 6, 1, 3 }, { 0, 2, 1, 2 }, { 1, 9, 2, 4 } } };
    const std::array<int, 1> play1{ 1 };
    filing.step(first, play1);
    assert(filing.of(1, 5) > filing.of(0, 2) && filing.of(0, 2) > filing.of(1, 6));   // oldest first: 5 heads the list
    assert(filing.of(1, 9) == 0);                                                     // its room isn't in play
    // A summon made in room 1 (stamp 7) heads it.
    const std::array<Unit, 5> made{ { { 1, 5, 1, 1 }, { 1, 6, 1, 3 }, { 0, 2, 1, 2 }, { 1, 9, 2, 4 }, { 1, 0x85, 1, 7 } } };
    filing.step(made, play1);
    assert(filing.of(1, 0x85) > filing.of(1, 5));
    // Room 2 comes into play; monsters 6, 0x85 and 5 and player 2 cross into room 3, in play too. The sync re-files the
    // player first, then the monsters by bucket: 5 and 0x85 share bucket 5, the higher id first; 6 is bucket 6.
    const std::array<int, 3> play123{ 1, 2, 3 };
    const std::array<Unit, 5> moved{ { { 1, 5, 3, 1 }, { 1, 6, 3, 3 }, { 0, 2, 3, 2 }, { 1, 9, 2, 4 }, { 1, 0x85, 3, 7 } } };
    filing.step(moved, play123);
    assert(filing.of(1, 9) != 0 && filing.of(1, 9) < filing.of(0, 2));               // the packets come before the sync
    assert(filing.of(0, 2) < filing.of(1, 0x85) && filing.of(1, 0x85) < filing.of(1, 5) && filing.of(1, 5) < filing.of(1, 6));
    // Standing still: nothing changes. Room 3 leaves play: its units are dropped.
    const auto before = filing.of(1, 6);
    filing.step(moved, play123);
    assert(filing.of(1, 6) == before);
    const std::array<int, 2> play12{ 1, 2 };
    filing.step(moved, play12);
    assert(filing.of(1, 6) == 0 && filing.of(0, 2) == 0 && filing.of(1, 9) != 0);
    std::puts("OK: the client files players and monsters as game.exe's room lists hold them");
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_unit_filing: %s\n", error.what());
    return 1;
}
