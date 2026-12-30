// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The monsters of a level left behind, on made-up rows and one made-up room (test_left_behind has the game's own):
// a room no player is near is freed (FUN_0052d240) and its monsters are put away (FUN_005431f0, FUN_005421a0), then stand
// there again (FUN_005424f0), whole from 7500 frames on (0x542819); a pinned room (FUN_0061aed0) stays up. In one that
// stayed up, a swing that ran out strikes no one, and a leap or a nest still under way goes on.
#include "../test_data.hpp"

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <spawning.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <span>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kFallen = 19, kWounded = 40, kWhole = 100;
constexpr std::uint32_t kLeft = 100'000;                     // the ms the hero leaves at

Level field_of(int level_id) {
    Level level{};
    level.id = level_id;
    level.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    level.walk.assign(std::size_t{ 80 } * 80, 0);
    level.rooms.resize(1);
    level.rooms[0].width = level.rooms[0].height = 16;
    return level;
}

// A wounded Fallen on the field, mid-swing: its blow due 200 ms after the hero leaves, its swing over at 400.
Monster& put_fallen(const GameData& data, Fight& fight) {
    fight.monsters.clear();
    auto& foe = fight.monsters.emplace_back();
    foe.id = 1000;
    foe.type = kFallen;
    foe.stats.hit_points = kWhole;
    foe.hit_points = kWounded;
    foe.unit.x = foe.unit.y = 4.5f;
    set_mode(data, foe, "A1", kLeft);
    foe.scheduled_action_ms = kLeft + 200;
    foe.mode_until = kLeft + 400;
    foe.struck = false;
    return foe;
}

// Ten sweeps and more with no player near: the rooms that went.
std::vector<std::pair<const Level*, std::size_t>> sweeps(const GameData& data, Spawning& spawning, std::span<const RoomPosition> pins) {
    std::vector<std::pair<const Level*, std::size_t>> gone;
    for (int frame = 0; frame < 12 * 12; ++frame)
        for (const auto& entry : sweep_idle_rooms(data, spawning, {}, pins)) gone.push_back(entry);
    return gone;
}

void freed_and_back(const GameData& data, const Level& field, const Level& elsewhere, std::uint32_t frames_away, int life_back) {
    World world{ &data, 5, 5 };
    auto& fight = world.fight;
    auto& rooms = fight.spawning.levels[&field];
    rooms.live = { true };
    rooms.order = { 0 };
    fight.enter(&field);
    auto& left = put_fallen(data, fight);
    left.poison_until = left.laid_until = kLeft + 1'000'000;
    fight.enter(&elsewhere);

    const std::vector<RoomPosition> pins{ { &field, 4.5f, 4.5f } };
    const auto pinned = sweeps(data, fight.spawning, pins);
    assert(pinned.empty() && rooms.live[0]);                 // an open town portal's room is never freed

    const auto freed = sweeps(data, fight.spawning, {});
    assert(freed.size() == 1 && freed[0].first == &field && !rooms.live[0]);
    constexpr std::uint32_t kFreedFrame = 500, kFreedAt = kLeft + 6000;
    fight.put_away(freed, kFreedFrame, kFreedAt);
    const auto& stored = fight.kept.at(&field).front();
    assert(stored.away && !stored.targetable() && stored.mode == "NU" && stored.poison_until <= kFreedAt && stored.laid_until <= kFreedAt);

    fight.enter(&field);
    fight.bring_back(kFreedFrame + frames_away);
    assert(fight.monsters.front().away);                     // not before its room is up
    rooms.live[0] = true;
    fight.bring_back(kFreedFrame + frames_away);
    const auto& foe = fight.monsters.front();
    assert(!foe.away && foe.targetable() && foe.mode == "NU" && foe.hit_points == life_back);
}

void stayed_up(const GameData& data, const Level& field) {
    World world{ &data, 5, 5 };
    auto& fight = world.fight;
    fight.enter(&field);

    const auto* foe = &put_fallen(data, fight);
    fight.stand_down(kLeft + 120);                           // back before its blow: it's still to come
    assert(foe->mode == "A1" && !foe->struck);
    fight.stand_down(kLeft + 240);                           // after it: it struck no one, and the swing plays out
    assert(foe->mode == "A1" && foe->struck);
    fight.stand_down(kLeft + 1000);                          // long over
    assert(foe->mode == "NU" && foe->struck);

    const auto leaper = [&]() -> Monster& {
        auto& made = put_fallen(data, fight);
        made.leaping = true;
        made.leap_until = kLeft + 300;
        made.seq_mode = "A1";
        made.leap_to_x = made.leap_to_y = 6.5f;
        return made;
    };
    foe = &leaper();
    fight.stand_down(kLeft + 240);                           // in the air: it flies on
    assert(foe->leaping && foe->mode == "A1" && !foe->struck && foe->unit.x == 4.5f);
    fight.stand_down(kLeft + 1000);                          // down long since, where it was to land
    assert(!foe->leaping && foe->mode == "NU" && foe->unit.x == 6.5f && foe->unit.y == 6.5f);

    auto& nester = put_fallen(data, fight);
    nester.nesting = true;
    nester.seq_mode = "A1";
    fight.stand_down(kLeft + 240);                           // its young still to come
    assert(nester.nesting && nester.mode == "A1");
    fight.stand_down(kLeft + 1000);
    assert(!nester.nesting && nester.mode == "NU");
}

}  // namespace

int main() try {
    d2d::test::TestData made;
    made.monster(kFallen, "fallen1");
    const Level field = field_of(d2d::rules::level_ids::kBloodMoor);
    const Level elsewhere = field_of(d2d::rules::level_ids::kBloodMoor + 1);
    freed_and_back(made.data, field, elsewhere, 7499, kWounded);
    freed_and_back(made.data, field, elsewhere, 7500, kWhole);
    stayed_up(made.data, field);
    std::puts("OK: put away and back, a pinned room, a swing, a leap and a nest left behind");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_left_behind_rules: %s\n", error.what());
    return 1;
}
