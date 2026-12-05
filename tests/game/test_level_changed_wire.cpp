// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A level change crosses the view codec with both its flags: the automap kept,
// and whether it was a warp (the host's S->C 0x15 with flag 1, FUN_00554ea0's
// 0x10000), which starts the client's fade from black (FUN_004654c0 ->
// FUN_004dbfe0). Every View goes through the codec, a local game's too.

#include <gamedata.hpp>
#include <replication.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <variant>

using namespace d2d::game;

int main() try {
    GameData game_data;
    View sent;
    sent.level = &game_data.town;
    sent.events.push_back(ev::LevelChanged{ &game_data.town, true, true });     // a waypoint, a portal
    sent.events.push_back(ev::LevelChanged{ &game_data.town, true, false });    // a walk over an outdoor edge
    sent.events.push_back(ev::LevelChanged{ &game_data.town, false, false });   // a respawn

    ViewEncoder encoder;
    View received;
    assert(apply_view(game_data, encode_view(game_data, sent, encoder), received));
    assert(received.events.size() == 3);
    const auto* warp = std::get_if<ev::LevelChanged>(&received.events[0]);
    const auto* walk = std::get_if<ev::LevelChanged>(&received.events[1]);
    const auto* respawn = std::get_if<ev::LevelChanged>(&received.events[2]);
    assert(warp && walk && respawn);
    assert(warp->from == &game_data.town && warp->keep_map && warp->warp);
    assert(walk->keep_map && !walk->warp);
    assert(!respawn->keep_map && !respawn->warp);
    std::printf("OK: a level change's warp flag round-trips the view codec\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
