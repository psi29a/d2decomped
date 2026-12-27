// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: dcc font game net rules
// test-sources: apps/d2d/session/roster_click.cpp
// test-includes: apps/d2d
// A box click on the Party screen in a game game.exe hosts: C->S 0x5d carries the action (1 loot, 2 hear, 3 squelch,
// 4 hostile: FUN_00479da0, FUN_00479de0, FUN_00479e20, FUN_00479fe0), not the relation's flag bit, which the host would
// read as 4 hostile for Squelch and 8 accept for Hostile. Hostile on someone in our party takes us out of it (0x47a05b).
// This does not run NetGame.
#include "panels/party.hpp"
#include "session/roster_click.hpp"

#include <d2gs/c2s.hpp>
#include <d2gs/wire.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

namespace {

constexpr std::uint32_t kOwn = 1, kOther = 7;

d2d::client::PartyRoster roster_of(int own_party, int other_party, int level, int flags) {
    d2d::client::PartyRoster roster;
    roster.join(kOwn).party = own_party;
    auto& other = roster.join(kOther);
    other.party = other_party;
    other.level = level;
    other.flags = flags;
    return roster;
}

}  // namespace

int main() try {
    using d2d::client::roster_box_click;
    struct Box { int flag, action; };
    for (const auto& [flag, action] : { Box{ 1, 1 }, Box{ 2, 2 }, Box{ 4, 3 }, Box{ 8, 4 } }) {
        auto roster = roster_of(0xffff, 0xffff, 9, 0);
        const auto turned_on = roster_box_click(roster, kOwn, kOther, flag);
        assert((d2d::net::d2gs::c2s::relation(std::uint8_t(turned_on.sent.type), turned_on.sent.enable, kOther)
                == d2d::net::d2gs::Bytes{ 0x5d, std::uint8_t(action), 1, kOther, 0, 0, 0 }));
        assert(roster.find(kOther)->flags == flag && !turned_on.leaves_party);   // both in no party: not a shared one
        const auto turned_off = roster_box_click(roster, kOwn, kOther, flag);
        assert(turned_off.sent.type == action && !turned_off.sent.enable && roster.find(kOther)->flags == 0);
    }
    // Hostile under level 9: nothing sent, nothing flipped; already hostile, it goes off.
    auto low = roster_of(4, 4, 8, 0);
    const auto refused = roster_box_click(low, kOwn, kOther, 8);
    assert(refused.sent.type == 0 && !refused.leaves_party && low.find(kOther)->flags == 0);
    low.find(kOther)->flags = 8;
    const auto peace = roster_box_click(low, kOwn, kOther, 8);
    assert(peace.sent.type == 4 && !peace.sent.enable && !peace.leaves_party && low.find(kOther)->flags == 0);
    // Out of the party: hostile turned on, and theirs is ours.
    auto shared = roster_of(4, 4, 9, 0);
    assert(!roster_box_click(shared, kOwn, kOther, 4).leaves_party);
    assert(roster_box_click(shared, kOwn, kOther, 8).leaves_party);
    auto apart = roster_of(4, 5, 9, 0);
    assert(!roster_box_click(apart, kOwn, kOther, 8).leaves_party);
    // A player with no record: nothing.
    assert(roster_box_click(shared, kOwn, 99, 4).sent.type == 0);
    std::puts("test_roster_click: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_roster_click: %s\n", error.what());
    return 1;
}
