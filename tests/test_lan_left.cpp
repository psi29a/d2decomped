// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// test-includes: apps/d2d
// The line for a player off a LAN game (apps/d2d/session/lan_left.hpp): the strings game.exe's client shows for its
// host's 0x5a after a leave and after a third failed send (tools/emu/host_session.py).
#include "session/lan_left.hpp"

#include <world.hpp>
#include <world/events.hpp>

#include <cstdio>
#include <exception>
#include <stdexcept>

int main() try {
    using namespace d2d::client;
    const auto left = lan_left("Ann", false), dropped = lan_left("Ann", true);
    const bool named = left.kind == d2d::game::ev::Message::left && dropped.kind == left.kind && left.name == "Ann" && dropped.name == "Ann";
    if (!named || lan_left_string(left.sub) != 0xe3a || lan_left_string(dropped.sub) != 0xe37) throw std::runtime_error("the line");
    std::puts("test_lan_left: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
