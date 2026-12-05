// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// An item's time on the floor in the world (World::ground_expiry_frame),
// with the game's MPQs (D2_MPQ_DIR, as test_game; it skips without):
// - it takes its deadline the frame it lands (FUN_00558a10: a normal axe
//   15000 frames on);
// - the sweep (FUN_0052d310, every 1500th frame) takes it on that frame
//   once its time has come (FUN_00558b90), not before, and leaves one
//   whose time is later;
// - its room released (the player gone to the Blood Moor's middle:
//   sweep_idle_rooms, FUN_0052d240), it is kept with a fresh deadline
//   (FUN_00541b10); its room up again, it lies on with 15000 frames at
//   least (FUN_00541990).
// The rules themselves are checked against game.exe in tests/test_ground_expiry.cpp.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

namespace filesystem = std::filesystem;
using namespace d2d::game;
using d2d::d2s::Item;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !filesystem::exists(filesystem::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? filesystem::path(patch) : filesystem::path{}, 0x1234);
    if (!data || data->town.id != 1) { std::puts("FAIL: load_game_data failed"); return 1; }
    int failed = 0;
    const auto expect = [&](bool good, const char* what) {
        if (!good) { std::printf("FAIL: %s\n", what); ++failed; }
    };

    d2d::rules::Rng rng(7);
    constexpr int kBarbarian = 4;
    auto made = new_character(*data, kBarbarian, "Leaver", false, true, rng);
    Character character;
    character.character_class = kBarbarian;
    character.name = "Leaver";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    World world(&*data, -1, -1);
    world.enter(character);
    std::uint32_t now_ms = 1000 * kTickMs;
    const auto frame = [&] { return world.quest_clock.frame; };
    const auto tick = [&] { world.tick({}, now_ms + kTickMs, now_ms); now_ms += kTickMs; };
    const auto axe = [] {
        Item item;
        item.code = "hax";
        item.identified = true;
        item.durability = item.max_durability = 40;
        return item;
    };

    world.loot.place(axe(), world.actor->player.x, world.actor->player.y, now_ms);
    expect(world.loot.ground.size() == 1, "the axe lies on the floor");
    for (int frames = 0; frames < 10 && !world.loot.ground[0].timed; ++frames) tick();
    expect(world.loot.ground[0].timed && world.loot.ground[0].expires == frame() + 15000, "a normal axe goes 15000 frames after it lands");
    std::printf("OK: deadline %u at frame %u\n", world.loot.ground[0].expires, frame());

    // Its time put on the next sweep frame but two; a second item's one after.
    const std::uint32_t sweep_at = (frame() / 1500 + 2) * 1500;
    world.quest_clock.frame = sweep_at - 5;
    world.loot.ground[0].expires = sweep_at - 2;
    world.loot.place(axe(), world.actor->player.x, world.actor->player.y, now_ms);
    tick();
    expect(world.loot.ground.size() == 2 && world.loot.ground[1].timed, "the second axe lies with its deadline");
    world.loot.ground[1].expires = sweep_at + 1;
    while (frame() < sweep_at - 1) tick();
    expect(world.loot.ground.size() == 2, "nothing goes before the sweep frame, though the first's time has come");
    tick();
    expect(frame() == sweep_at && world.loot.ground.size() == 1 && world.loot.ground[0].expires == sweep_at + 1,
           "the sweep frame takes the first and leaves the second");
    std::printf("OK: the sweep at frame %u\n", sweep_at);

    // To the Blood Moor's middle: the town's rooms are released and the axe kept.
    const Level* town = world.level;
    const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
    expect(moor != nullptr, "the Blood Moor");
    if (!moor) return 1;
    const auto [mid_x, mid_y] = moor->nearest_free(float(moor->ds1.width()) / 2, float(moor->ds1.height()) / 2);
    const auto [town_x, town_y] = std::pair{ world.actor->player.x, world.actor->player.y };
    world.arrive(moor, mid_x, mid_y, "a test");
    auto& kept = world.loot.kept[town];
    expect(kept.size() == 1, "the town's floor kept");
    std::uint32_t slept_at = 0;
    for (int frames = 0; frames < 400 && !kept.empty() && !kept[0].asleep; ++frames) {
        tick();
        slept_at = frame();
    }
    expect(!kept.empty() && kept[0].asleep && kept[0].expires == slept_at + 15000, "its room released, it gets a fresh 15000 frames");
    std::printf("OK: asleep at frame %u\n", slept_at);

    // Back after 100 frames: up with 15000 frames from then, more than it had.
    for (int frames = 0; frames < 100; ++frames) tick();
    world.arrive(town, town_x, town_y, "a test");
    std::uint32_t woke_at = 0;
    for (int frames = 0; frames < 400 && !world.loot.ground.empty() && world.loot.ground[0].asleep; ++frames) {
        tick();
        woke_at = frame();
    }
    expect(world.loot.ground.size() == 1 && !world.loot.ground[0].asleep && world.loot.ground[0].expires == woke_at + 15000,
           "its room up again, it lies on with 15000 frames");
    std::printf("OK: awake at frame %u\n", woke_at);
    return failed ? 1 : 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_ground_expiry_world: %s\n", error.what());
    return 1;
}
