// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A LAN joiner hears that a unit charges, and which way, or whirls (UnitState::rush): its copies are drawn there too; and its cast's light.

#include <ai/units.hpp>
#include <protocol.hpp>
#include <replication.hpp>

#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    int wrong = 0;
    for (const Rush sent : { Rush{}, Rush{ Rush::charge, -32, 7, 2 }, Rush{ .kind = Rush::whirl, .facing = 41 } }) {
        UnitState unit;
        unit.rush = sent;
        unit.jump_step = 3;
        unit.cast_light = 9;
        unit.cast_lights = 4;
        wire::Out out;
        out.u8(0);                          // a message id: In starts past it
        wire::unit(out, unit);
        out.u8(0x5a);
        wire::In input{ out.bytes };
        const auto heard = wire::unit(input);
        if (heard.rush.kind != sent.kind || heard.rush.way_x != sent.way_x || heard.rush.way_y != sent.way_y || heard.rush.held != sent.held || heard.rush.facing != sent.facing || heard.jump_step != 3) ++wrong;
        if (heard.cast_light != 9 || heard.cast_lights != 4) ++wrong;
        if (input.get<std::uint8_t>() != 0x5a) ++wrong;
    }
    std::printf("%d wrong\n", wrong);
    return wrong == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_rush_wire: %s\n", error.what());
    return 1;
}
