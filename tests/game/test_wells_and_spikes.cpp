// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Timed objects of the World with no game data: a well's drinks come back one
// at a time, Parm0 + 1 frames after each (FUN_005858a0, FUN_00581510), and
// floor spikes spring 25 frames after someone steps on, strike who's still
// there and go back in (FUN_005818b0; tests/floor_spikes_cases.inc is
// tools/emu/floor_spikes.py's).
#include <character.hpp>
#include <clickables.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <world.hpp>

#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

namespace {
struct Case { int state, mode, touched, state_after, mode_set, next_frames; };
constexpr Case kCases[] = {
#include "../floor_spikes_cases.inc"
};

int failures = 0;
void check(bool passed, const char* what) {
    if (!passed) { std::fprintf(stderr, "FAIL: %s\n", what); ++failures; }
}

constexpr std::uint32_t kStart = 1000 * kTickMs;

Level field_with(int object_id, int operate_fn) {
    Level field;
    field.id = 2;
    field.ds1 = d2d::ds1::Map(16, 8, 1, 1);
    field.walk.assign(std::size_t(16 * 5) * std::size_t(8 * 5), 0);
    field.rooms.push_back({ .x = 0, .y = 0, .width = 16, .height = 8 });
    Npc object;
    object.root = "objects";
    object.object_id = object_id;
    object.operate_fn = operate_fn;
    object.x = 4.1f; object.y = 4.1f;
    object.size_x = object.size_y = 1;
    object.frames[1] = 30;
    object.parm[0] = 750; object.parm[2] = 1;
    object.seed = d2d::rules::Rng{ 99 };
    field.npcs.push_back(std::move(object));
    return field;
}
}  // namespace

int main() try {
    using namespace d2d::d2s;
    for (const auto& expected : kCases) {
        const auto step = d2d::rules::spike_step(expected.state, expected.mode, expected.touched > 0, 30);
        check(step.state == expected.state_after && step.mode == expected.mode_set && step.next_frames == expected.next_frames, "a spike step differs from game.exe's");
    }

    GameData data;
    {
        const Level field = field_with(0, d2d::rules::operate_fn::kWell);
        World world(&data, -1, -1);
        world.level = &field;
        world.actor->player.x = 4.3f; world.actor->player.y = 4.1f;
        auto& stats = world.actor->character.stats.values;
        const auto mode = [&] { return world.doors.at({ &field, 0 }).mode; };
        const auto drink = [&](std::uint32_t now) {
            stats[kLife] = 1 << 8; stats[kMaxLife] = 100 << 8;
            world.operate(0, now);
        };
        drink(kStart);
        check(mode() == 1, "the first drink");
        drink(kStart + 100 * kTickMs);
        check(mode() == 2, "the second drink");
        world.object_events_frame(kStart + 750 * kTickMs);
        check(mode() == 2, "nothing is back before 751 frames");
        world.object_events_frame(kStart + 751 * kTickMs);
        check(mode() == 1, "the first drink is back after 751 frames");
        world.object_events_frame(kStart + 851 * kTickMs);
        check(mode() == 0 && world.object_events.empty(), "and the second, 751 after it");
    }
    {
        const Level field = field_with(d2d::rules::object_ids::kTombSpikes, 11);
        World world(&data, -1, -1);
        world.level = &field;
        auto& player = world.actor->player;
        auto& stats = world.actor->character.stats.values;
        stats[kLife] = stats[kMaxLife] = 1000 << 8;
        player.x = 8.1f; player.y = 4.1f;
        world.init_new_objects();
        check(world.object_events.size() == 1, "spikes are timed as they're made");
        const std::uint32_t armed = world.object_events.front().due;
        const auto run = [&](std::uint32_t frames) { for (std::uint32_t frame = 0; frame < frames; ++frame) world.object_events_frame(armed + frame * kTickMs); };
        run(200);
        check(stats[kLife] == 1000 << 8, "nobody near, nobody hurt");
        player.x = 4.1f;
        const std::uint32_t on_it = world.object_events.front().due;
        world.object_events_frame(on_it);
        check(stats[kLife] == 1000 << 8 && world.object_events.front().count == 1, "stepped on: sprung, not struck yet");
        world.object_events_frame(on_it + 25 * kTickMs);
        check(world.doors.at({ &field, 0 }).mode == 1 && world.object_events.front().count == 2, "still there 25 frames on: out");
        check(world.actor->struck_by.kind == 2, "and struck");
        world.object_events_frame(on_it + 56 * kTickMs);
        check(world.doors.at({ &field, 0 }).mode == 0 && world.object_events.front().count == 0, "in again 31 frames later");
    }
    if (failures) return 1;
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
