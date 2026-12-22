// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The client's do 55 (FUN_004d8260, "ancient death center"): every third frame a cloud from a subtile
// -1..0 off it, sent -10..9 off, four steps of the missile's client seed (+0x20): its room's client
// stream stepped once, {low, 666} (FUN_00465fd0, client_unit_seed). No game data: rows typed in.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <missile_flight.hpp>
#include <rules.hpp>

#include <array>
#include <cassert>
#include <cmath>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

using namespace d2d::game;

int main() try {
    Level open;
    open.ds1 = d2d::ds1::Map(9, 9, 1, 1);
    open.walk.assign(40 * 40, 0);
    open.rooms.resize(1);
    open.rooms[0].x = open.rooms[0].y = 0;
    open.room1_seeds = { 77 };
    GameData::MissileInfo center, cloud;
    center.clt_do = 55;
    Missile ancient;
    ancient.info = &center;
    ancient.sub = &cloud;
    ancient.x = ancient.y = 4.1f;                  // subtile (20, 20), in the room
    ancient.born = 0; ancient.dies = 100000;
    std::vector<Missile> missiles;
    missiles.push_back(std::move(ancient));
    std::array<Foe, 1> foes{};
    foes[0].x = foes[0].y = 30.f;
    d2d::rules::Rng rng(7);
    const auto before = rng;
    missiles_update(open, missiles, foes, rng, 0, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                    [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {});
    assert(missiles.size() == 2);
    d2d::rules::Rng room{ 77 };
    d2d::rules::Rng seed{ room.next() };            // the missile's: its room's stream stepped once
    const int off_x = int(seed.next() % 20) - 10, off_y = int(seed.next() % 20) - 10;
    const float from_x = 20.f + float(seed.next() & 1) - 1, from_y = 20.f + float(seed.next() & 1) - 1;
    const auto& made = missiles[1];
    assert(made.info == &cloud && made.visual_only);
    assert(std::abs(made.x - (from_x + 0.5f) / 5) < 1e-4f && std::abs(made.y - (from_y + 0.5f) / 5) < 1e-4f);
    assert(made.aim_at && std::abs(made.aim_at->first - (from_x + float(off_x) + 0.5f) / 5) < 1e-4f && std::abs(made.aim_at->second - (from_y + float(off_y) + 0.5f) / 5) < 1e-4f);
    assert(rng.low == before.low && rng.high == before.high);   // the update's rng untouched
    assert(open.client_rooms[0].low == d2d::rules::Rng{ 77 }.next());   // the room's stream stepped once
    // Every client missile takes its seed as it's made, in the order they come, whether its do draws or not:
    // a plain one ahead of the ancient takes the stream's first step, the ancient the second.
    Level shared = std::move(open);
    shared.client_rooms.clear();
    shared.client_room_starts.clear();
    GameData::MissileInfo plain_row;
    Missile plain;
    plain.info = &plain_row;
    plain.x = plain.y = 4.3f;
    plain.born = 0; plain.dies = 100000;
    Missile second_ancient;
    second_ancient.info = &center;
    second_ancient.sub = &cloud;
    second_ancient.x = second_ancient.y = 4.1f;
    second_ancient.born = 0; second_ancient.dies = 100000;
    std::vector<Missile> pair;
    pair.push_back(std::move(plain));
    pair.push_back(std::move(second_ancient));
    missiles_update(shared, pair, foes, rng, 0, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                    [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {});
    d2d::rules::Rng stream{ 77 };
    const auto first_step = stream.next(), second_step = stream.next();
    assert(pair[0].client_seeded && pair[0].client_seed.low == first_step);
    d2d::rules::Rng ancient_seed{ second_step };
    const int second_off_x = int(ancient_seed.next() % 20) - 10;
    assert(pair.size() == 3 && pair[2].aim_at && std::abs(pair[2].aim_at->first - pair[2].x - float(second_off_x) / 5) < 1e-4f);
    // A maker's trail (do 31, FUN_005b01f0: Baal's cold missiles) on a new subtile: two, its way and the other. Each is
    // a new client unit: it takes its own seed as made, the room's next step, not its maker's.
    Level trail_level = std::move(shared);
    trail_level.client_rooms.clear();
    trail_level.client_room_starts.clear();
    GameData::MissileInfo maker_row, trail_row;
    maker_row.srv_do = 31;
    trail_row.vel = 8;
    Missile maker;
    maker.info = &maker_row;
    maker.sub = &trail_row;
    maker.x = maker.y = 4.1f;
    maker.velocity_x = 6;
    maker.aim_at = { 7.1f, 4.1f };
    maker.way_x = 0; maker.way_y = 15;                                   // across the line it was sent on
    maker.born = 0; maker.dies = 100000;
    std::vector<Missile> trailing;
    trailing.push_back(std::move(maker));
    missiles_update(trail_level, trailing, foes, rng, 40, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                    [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {});
    assert(trailing.size() == 3 && trailing[1].info == &trail_row && trailing[2].info == &trail_row);
    assert(trailing[1].velocity_y > 0 && trailing[2].velocity_y < 0 && std::abs(trailing[1].velocity_x) < trailing[1].velocity_y / 10);
    trailing[0].velocity_x = 0;                                          // it lays no more
    missiles_update(trail_level, trailing, foes, rng, 40, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                    [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {});
    d2d::rules::Rng trail_stream{ 77 };
    const auto maker_step = trail_stream.next(), trail_step = trail_stream.next();
    assert(trailing[0].client_seed.low == maker_step && trailing[1].client_seeded && trailing[1].client_seed.low == trail_step);
    std::printf("test_ancient_cloud: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_ancient_cloud: %s\n", error.what());
    return 1;
}
