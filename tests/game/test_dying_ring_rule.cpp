// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Fallen's dying scan (dying_near; FUN_005f02c0 0x5f02fd..0x5f03d6) on made-up data: each near room keeps
// the ids of the four units last to start dying in it (room1 +0x38, the ring FUN_0061afa0 fills at DT's start,
// FUN_005a6ff0), and one of them still a unit (FUN_00552f60), in DT, within 15 is seen. A unit gone from the game
// spends its slot; a raised unit that dies again takes a second one; a pet's death counts as a monster's; a
// room1 made again starts empty. No game files.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <spawning.hpp>
#include <test_data.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <functional>
#include <memory>
#include <vector>

using namespace d2d::game;

namespace {

Monster at(int id, float x, float y) {
    Monster monster;
    monster.id = id;
    monster.mode = "NU";
    monster.unit.x = x;
    monster.unit.y = y;
    return monster;
}

// A Fallen at (1.5, 1.5) (id 1) and the units about it, each of `pack` and `pets`, on one level.
struct Scene {
    const GameData& data;
    const Level& level;
    std::vector<Monster> pack{ at(1, 1.5f, 1.5f) };
    std::vector<Monster> pets;
    Spawning spawning;
    Scene(const GameData& game_data, const Level& stands_on) : data(game_data), level(stands_on) {
        spawning.each_unit = [this](const std::function<void(const Level&, const Monster&)>& visit) {
            for (const auto& monster : pack) visit(level, monster);
            for (const auto& pet : pets) visit(level, pet);
        };
    }
    // A unit beside the Fallen (3 subtiles) or 25 subtiles off, into DT; then the frame's ring.
    void dies(Monster& unit) {
        set_mode(data, unit, "DT", 0);
        ring_deaths(spawning);
    }
    Monster& beside(int id) { return pack.emplace_back(at(id, 2.1f, 1.5f)); }
    Monster& off(int id) { return pack.emplace_back(at(id, 6.5f, 6.5f)); }
    bool sees() { return dying_near(data, level, spawning, pack[0]); }
};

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

    const auto sees = [&](int deaths, bool first_still_dying) {
        Scene scene(data, level);
        scene.dies(scene.beside(2));
        for (int k = 1; k < deaths; ++k) scene.dies(scene.off(2 + k));
        if (!first_still_dying) scene.pack[1].mode = "DD";
        return scene.sees();
    };
    assert(sees(1, true) && sees(4, true));
    std::puts("OK: a dying unit within 15 among the room's last four deaths is seen");
    assert(!sees(5, true));
    std::puts("OK: a fifth death in the room takes the first off the ring");
    assert(!sees(1, false));
    std::puts("OK: one no longer in DT isn't");
    {
        Scene scene(data, level);
        scene.dies(scene.beside(2));
        for (int id = 3; id <= 6; ++id) scene.dies(scene.off(id));   // 2's slot goes to 6
        scene.pack.erase(scene.pack.begin() + 2);                    // 3 leaves the game: its slot stays spent
        assert(!scene.sees());
    }
    std::puts("OK: a unit gone from the game spends its slot; the one before it doesn't come back");
    {
        Scene scene(data, level);
        scene.dies(scene.beside(2));
        scene.dies(scene.off(3));
        scene.dies(scene.off(4));
        scene.pack[2].mode = "NU";                                    // 3 raised, and down again
        scene.dies(scene.pack[2]);
        assert(scene.sees());
        scene.dies(scene.off(5));                                     // the fifth death: 2's slot
        assert(!scene.sees());
    }
    std::puts("OK: a raised unit's second death takes a slot of its own");
    {
        Scene scene(data, level);
        scene.dies(scene.pets.emplace_back(at(9, 2.1f, 1.5f)));
        assert(scene.sees());
        for (int id = 2; id <= 4; ++id) scene.dies(scene.off(id));
        assert(scene.sees());
        scene.dies(scene.off(5));
        assert(!scene.sees());
    }
    std::puts("OK: a pet's death is on its room's ring as a monster's");
    {
        Scene scene(data, level);
        scene.dies(scene.beside(2));
        auto& state = scene.spawning.levels[&level];
        state.live.assign(1, true);
        state.idle_sweeps.assign(1, 10);
        assert(age_live_room(state, 0, false));                     // the room1 freed (FUN_0052d240)
        assert(!scene.sees());
    }
    std::puts("OK: a room1 made again starts with an empty ring (FUN_00619890 clears it)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_dying_ring_rule: %s\n", error.what());
    return 1;
}
