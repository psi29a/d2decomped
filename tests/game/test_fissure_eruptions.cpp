// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The fissures (object 399, InitFn 58 FUN_0054fdb0): their first eruption
// (event 8) the init's object-seed step % 250 + 25 frames on; each eruption
// (FUN_00581250) in NU / ON steps the seed for the next one, goes OP and ON
// FrameCnt1 + 1 frames later (event 1, FUN_00581490); one that comes while
// still OP queues nothing more (bugs.md #52); none erupts before its room
// is up; a level over the edge runs its own while its rooms are in play; a
// chest opened in the same frame draws the object seed first (the commands
// before the frame, FUN_0052cfe0; class 3 after class 0, FUN_005414d0).
// Needs the data.

#include <ai.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_builder.hpp>  // IWYU pragma: keep (GameData::builder's type)
#include <level_ids.hpp>
#include <object_ids.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    const auto* river = data->level(d2d::rules::level_ids::kRiverOfFlame);
    if (!river) { std::printf("SKIP: no River of Flame\n"); return D2D_TEST_SKIPPED; }
    if (!data->builder) { std::printf("SKIP: no level builder\n"); return D2D_TEST_SKIPPED; }
    Level one = *river;                                  // a fissure alone (fh, objects.txt 399)
    one.npcs.clear();
    auto object_seed = d2d::rules::Rng(99);
    auto roll = object_seed;
    add_object(*data, data->builder->objects, data->builder->obj_row, one, 399, 10, 10, object_seed);
    assert(one.npcs.size() == 1 && one.npcs[0].erupts == int(roll.next() % 250) + 25);   // InitFn 58's step

    d2d::rules::Rng rng(7);
    constexpr int kSorceress = 1;
    auto made = new_character(*data, kSorceress, "Headless", false, true, rng);
    Character character;
    character.character_class = kSorceress;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);

    one.npcs[0].erupts = 30;                             // its first eruption 30 frames on
    world.level = &one;
    world.npc_states = npc_start(one);
    const int on_frames = one.npcs[0].op_frames + 1;
    assert(on_frames == 50);                             // fh: FrameCnt1 49
    const std::uint32_t start = 1000 * kTickMs;
    auto seed = world.fight.spawning.objects;
    std::uint32_t now = start;
    for (; now < start + 30 * kTickMs; now += kTickMs) {
        world.fissure_frame(*world.level, world.npc_states, true, now);
        assert(world.npc_states[0].mode != "OP");
    }
    world.fissure_frame(*world.level, world.npc_states, true, now);                            // frame 30: event 8
    assert(world.npc_states[0].mode == "OP" && world.npc_states[0].mode_ms == now);
    const auto& erupting = world.fissures.at({ &one, 0 });
    assert(erupting.next_ms == now + std::uint32_t(seed.next() % 250 + 25) * kTickMs);
    assert(erupting.on_ms == now + std::uint32_t(on_frames) * kTickMs);
    const bool falls_in_op = erupting.next_ms < erupting.on_ms;   // a roll under 25 (bugs.md #52)
    world.fissure_frame(*world.level, world.npc_states, true, erupting.on_ms - kTickMs);
    assert(world.npc_states[0].mode == "OP");
    world.fissure_frame(*world.level, world.npc_states, true, erupting.on_ms);                 // event 1: ON
    assert(world.npc_states[0].mode == "ON" && erupting.stopped == falls_in_op);
    std::printf("OK: a fissure erupts at its init roll, OP then ON %d frames on\n", on_frames);

    // An eruption due while still OP: no more, ever.
    world.fissures.clear();
    world.npc_states = npc_start(one);
    world.fissure_frame(*world.level, world.npc_states, true, start);
    auto& stuck = world.fissures.at({ &one, 0 });
    stuck.next_ms = start;
    world.fissure_frame(*world.level, world.npc_states, true, start);                          // erupts: OP
    assert(world.npc_states[0].mode == "OP");
    stuck.next_ms = start + 10 * kTickMs;                // the next roll under 50 - 25
    world.fissure_frame(*world.level, world.npc_states, true, start + 10 * kTickMs);
    assert(stuck.stopped && world.npc_states[0].mode == "OP");
    world.fissure_frame(*world.level, world.npc_states, true, stuck.on_ms);
    assert(world.npc_states[0].mode == "ON");
    world.fissure_frame(*world.level, world.npc_states, true, stuck.on_ms + 1000 * kTickMs);
    assert(world.npc_states[0].mode == "ON" && stuck.stopped);
    std::printf("OK: one that falls in OP stops for good (bugs.md #52)\n");

    // Made as its room comes up (FUN_005559a0): no clock till then.
    if (const auto first_room = level_room(one, 0)) {   // moved into the level's first room
        one.npcs[0].x = float(first_room->x + first_room->width / 2);
        one.npcs[0].y = float(first_room->y + first_room->height / 2);
    }
    if (const int room = room_of(one, one.npcs[0].x, one.npcs[0].y); room >= 0) {
        world.fissures.clear();
        world.npc_states = npc_start(one);
        auto& rooms_kept = world.fight.spawning.levels[&one].rooms_up;
        rooms_kept.assign(std::size_t(room) + 1, false);
        world.fissure_frame(*world.level, world.npc_states, true, start);
        assert(!world.fissures.contains(std::pair{ static_cast<const Level*>(&one), 0 }));
        rooms_kept[std::size_t(room)] = true;
        world.fissure_frame(*world.level, world.npc_states, true, start + 5 * kTickMs);
        assert(world.fissures.at({ &one, 0 }).next_ms == start + 35 * kTickMs);
        std::printf("OK: its first eruption is timed from its room's coming up\n");
    } else std::printf("SKIP: the fissure's spot is in no room of the River of Flame\n");

    // Two due on one frame: the one filed first draws first (FUN_005416b0 files at the bucket's tail,
    // FUN_005414d0 walks it from the head), whatever their order in the level's list.
    Level two = *river;
    two.npcs.clear();
    auto two_seed = d2d::rules::Rng(5);
    add_object(*data, data->builder->objects, data->builder->obj_row, two, 399, 10, 10, two_seed);
    add_object(*data, data->builder->objects, data->builder->obj_row, two, 399, 20, 10, two_seed);
    assert(two.npcs.size() == 2);
    world.level = &two;
    world.npc_states = npc_start(two);
    world.fissures.clear();
    world.fissures[{ &two, 1 }] = { .next_ms = start, .filed = 1 };
    world.fissures[{ &two, 0 }] = { .next_ms = start, .filed = 2 };
    auto draws = world.fight.spawning.objects;
    const auto first_draw = std::uint32_t(draws.next() % 250 + 25), second_draw = std::uint32_t(draws.next() % 250 + 25);
    world.fissure_frame(*world.level, world.npc_states, true, start);
    assert(world.fissures.at({ &two, 1 }).next_ms == start + first_draw * kTickMs);
    assert(world.fissures.at({ &two, 0 }).next_ms == start + second_draw * kTickMs);
    assert(world.fissures.at({ &two, 1 }).filed < world.fissures.at({ &two, 0 }).filed);   // refiled in that order
    std::printf("OK: a frame's eruptions draw in the order they were filed\n");

    // A level over the edge: its fissures run once its rooms are in play, not before (no room list: none up).
    world.fissures.clear();
    world.fight.spawning.levels.erase(&one);
    auto edge_states = npc_start(one);
    world.fissure_frame(one, edge_states, false, start);
    assert(world.fissures.empty());
    world.fight.spawning.levels[&one].rooms_up.assign(one.rooms.size(), true);
    world.fissure_frame(one, edge_states, false, start);
    assert(world.fissures.contains(std::pair{ static_cast<const Level*>(&one), 0 }));
    world.fight.spawning.levels.erase(&one);
    std::printf("OK: a level over the edge runs its fissures while its rooms are in play\n");

    // In a frame: the commands and the players' turns first (FUN_0052cfe0 before FUN_0052fc20; FUN_005414d0's
    // class 3 after class 0), so a chest opened that frame draws the object seed before the eruption due then.
    Level both = *river;
    both.npcs.clear();
    auto both_seed = d2d::rules::Rng(3);
    int chest_row = -1;
    for (int row = 0; row < 600 && chest_row < 0; ++row) {
        Level probe = *river;
        probe.npcs.clear();
        auto probe_seed = d2d::rules::Rng(3);
        add_object(*data, data->builder->objects, data->builder->obj_row, probe, row, 10, 10, probe_seed);
        if (probe.npcs.size() == 1 && probe.npcs[0].operate_fn == d2d::rules::operate_fn::kChest && !probe.npcs[0].locked) chest_row = row;
    }
    assert(chest_row >= 0);
    const auto [spot_x, spot_y] = river->nearest_free(float(river->ds1.width()) / 2, float(river->ds1.height()) / 2);
    add_object(*data, data->builder->objects, data->builder->obj_row, both, 399, int(spot_x) + 6, int(spot_y), both_seed);
    add_object(*data, data->builder->objects, data->builder->obj_row, both, chest_row, int(spot_x), int(spot_y), both_seed);
    assert(both.npcs.size() == 2 && both.npcs[1].operate_fn == d2d::rules::operate_fn::kChest);
    world.level = &both;
    world.fight.enter(&both);
    world.npc_states = npc_start(both);
    world.fissures.clear();
    world.actor->player.x = both.npcs[1].x + 0.6f;
    world.actor->player.y = both.npcs[1].y;
    const std::uint32_t frame = 5000 * kTickMs;
    world.fissures[{ &both, 0 }] = { .next_ms = frame + kTickMs, .filed = 1 };
    const auto before = world.fight.spawning.objects;
    world.apply(cmd::Interact{ 1 }, frame);
    world.tick({}, frame + kTickMs, frame);
    assert(world.operated.contains({ &both, 1 }));                                  // opened this frame
    const auto after = world.fight.spawning.objects;
    auto one_step = before;
    one_step.next();
    assert(after.low != one_step.low);                                              // the chest drew too
    assert(world.fissures.at({ &both, 0 }).next_ms == frame + kTickMs + (after.low % 250 + 25) * kTickMs);   // the eruption's draw is the frame's last
    std::printf("OK: a chest opened in the eruption's frame draws the object seed first\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_fissure_eruptions: %s\n", error.what());
    return 1;
}
