// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Fallen's dying scan (dying_near; FUN_005f02c0 0x5f02fd..0x5f03d6) on made-up data: in each near room only the
// four units last to start dying there count (the ring FUN_0061afa0 fills at DT's start, FUN_005a6ff0), one still
// in DT within 15. No game files.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <test_data.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <memory>
#include <vector>

using namespace d2d::game;

namespace {

Monster at(float x, float y) {
    Monster monster;
    monster.mode = "NU";
    monster.unit.x = x;
    monster.unit.y = y;
    return monster;
}

}  // namespace

int main() try {
    d2d::test::TestData test_data;
    auto& data = test_data.data;
    data.levels[2] = std::make_unique<Level>();
    Level& level = *data.levels[2];
    level.id = 2;
    level.ds1 = d2d::ds1::Map(8, 8, 0, 0);
    auto& room = level.rooms.emplace_back();
    room.x = 0, room.y = 0, room.width = 8, room.height = 8;
    level.room_flags.push_back(0);

    // A Fallen at (1.5, 1.5); `deaths` units started dying in turn, the first beside it (3 subtiles), the rest at
    // (6.5, 6.5), 25 subtiles off.
    const auto sees = [&](int deaths, bool first_still_dying) {
        std::vector<Monster> pack{ at(1.5f, 1.5f) };
        for (int k = 0; k < deaths; ++k) {
            auto& dying = pack.emplace_back(k == 0 ? at(2.1f, 1.5f) : at(6.5f, 6.5f));
            set_mode(data, dying, "DT", 0);
        }
        if (!first_still_dying) pack[1].mode = "DD";
        return dying_near(data, level, pack, pack[0]);
    };
    assert(sees(1, true) && sees(4, true));
    std::puts("OK: a dying unit within 15 among the room's last four deaths is seen");
    assert(!sees(5, true));
    std::puts("OK: a fifth death in the room takes the first off the ring");
    assert(!sees(1, false));
    std::puts("OK: one no longer in DT isn't");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_dying_ring_rule: %s\n", error.what());
    return 1;
}
