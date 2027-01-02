// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A missile's height (Shot::motion_z: Hurricane's debris, rand(cltcalc2) up, FUN_004f1a30) crosses the
// view codec. Every View goes through it, a local game's too (ClientSession::publish), so without it the
// debris drew on the ground. Its motion record as launched (Shot::motion: Meteor's fall) and its own light
// radius (Shot::light: the centre's growing light, the white light's 12) cross it too, with the host's clock
// they're timed on (View::clock_ms, which a LAN joiner moves them off).

#include <gamedata.hpp>
#include <level.hpp>
#include <motion.hpp>
#include <replication.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <span>

using namespace d2d::game;

int main() try {
    GameData game_data;
    auto& swoosh = game_data.missiles["hurricaneswoosh"];
    swoosh.name = "hurricaneswoosh";
    View sent;
    sent.level = &game_data.town;
    View::Shot lifted;
    lifted.info = &swoosh; lifted.x = 10.5f; lifted.y = 20.25f; lifted.dir = 7; lifted.born = 1200; lifted.motion_z = -25; lifted.dies = 2400;
    View::Shot grounded = lifted;
    grounded.motion_z = 0;
    grounded.motion = { { -885, 0, 1475 }, { 15, 0, -25 } };
    grounded.motion.toss = { 30, 20, -2048, false, 2, 50 };
    grounded.motion.ahead = 1;
    grounded.light = 12;
    sent.missiles = { lifted, grounded };
    sent.clock_ms = 123456;

    ViewEncoder encoder;
    View received;
    assert(apply_view(game_data, encode_view(game_data, sent, encoder), received));
    assert(received.missiles.size() == 2 && received.clock_ms == 123456);
    assert(received.missiles[0].host_born == 1200 && received.missiles[1].host_born == 1200);   // the fire's seed key, kept as sent
    assert(received.missiles[0].info == &swoosh && received.missiles[0].motion_z == -25 && received.missiles[0].dies == 2400);
    assert(received.missiles[1].motion_z == 0 && received.missiles[1].dir == 7 && received.missiles[1].born == 1200);
    assert(received.missiles[0].motion.none() && received.missiles[0].light == -1 && received.missiles[1].light == 12);
    assert(received.missiles[1].motion.position == grounded.motion.position && received.missiles[1].motion.velocity == grounded.motion.velocity);
    assert(received.missiles[1].motion.toss == grounded.motion.toss && received.missiles[1].motion.ahead == 1);

    // A View cut short past its missiles doesn't apply: a joiner goes on showing the ones it has, on its own clock.
    received.missiles[0].born = 77;
    sent.missiles.pop_back();
    sent.clock_ms = 123496;
    auto cut = encode_view(game_data, sent, encoder);
    cut.pop_back();
    const bool applied = apply_view(game_data, cut, received);
    assert(!applied && received.missiles.size() == 2 && received.missiles[0].born == 77 && received.clock_ms == 123456);
    const Level elsewhere;
    received.level = &elsewhere;
    for (const std::size_t header : { 1u, 2u, 5u }) {              // cut before its level's id ends: no other level yet
        const bool read = apply_view(game_data, std::span(cut).first(header), received);
        assert(!read && received.level == &elsewhere && received.missiles.size() == 2);
    }
    const auto shown = received.missiles;                        // but not the ones of the level it was on before
    const bool crossed = apply_view(game_data, cut, received);
    assert(!crossed && received.missiles.empty());
    received.level = &elsewhere;
    received.missiles = shown;
    sent.missiles.clear();
    sent.monsters.emplace_back().type = 5;                       // no such monster: refused before the View's end
    ViewEncoder fresh;
    const bool unknown = apply_view(game_data, encode_view(game_data, sent, fresh), received);
    assert(!unknown && received.missiles.empty());
    std::printf("OK: a missile's height round-trips the view codec\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
