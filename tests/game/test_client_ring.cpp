// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The client's rooms past the near list (drlg.md "Entering a room"): FUN_0061b390 walks the near list three deep;
// each room first reached at depth 2, whichever level it's of, goes on the status-2 list at its tail, and the client's
// frame (FUN_0061b920, step_client_ring) brings them up from its head, one each 5 frames, so they're made in that
// depth-first order. The frame after the arrival's room1s only clears their count (+0x98). With the game's MPQs.
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <spawning.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

// Arrives in the Blood Moor, then steps the client's frames: each ring room comes up on its frame, in order.
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data) { std::puts("FAIL: load_game_data failed"); return 1; }
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
    assert(moor && !moor->rooms.empty());
    World world(&*data, -1, -1);
    // The Blood Moor's room nearest its middle.
    const float mid_x = float(moor->ds1.width()) / 2, mid_y = float(moor->ds1.height()) / 2;
    const auto [at_x, at_y] = moor->nearest_free(mid_x, mid_y);
    world.arrive(moor, at_x, at_y, "a test");
    const auto centre = [](const Level& level, int room) {
        const auto rect = level_room(level, std::size_t(room));
        return std::pair{ float(rect->x) + float(rect->width) / 2, float(rect->y) + float(rect->height) / 2 };
    };
    const auto first = near_rooms(*data, *moor, at_x, at_y);
    assert(!first.empty());
    std::vector<std::pair<const Level*, int>> ring;
    for (const auto& [level, room] : first) {
        const auto [room_x, room_y] = centre(*level, room);
        for (const auto& further : near_rooms(*data, *level, room_x, room_y))
            if (!std::ranges::contains(first, further) && !std::ranges::contains(ring, further)) ring.push_back(further);
    }
    assert(!ring.empty());
    auto& spawning = world.fight.spawning;
    const auto made = [&](const std::pair<const Level*, int>& entry) {
        const auto found = spawning.levels.find(entry.first);
        return found != spawning.levels.end() && std::ranges::contains(found->second.client_order, std::size_t(entry.second));
    };
    for (const auto& entry : ring) assert(!made(entry));          // not with the arrival's: they wait for the client's frames
    std::vector<int> frame_of(ring.size(), -1);
    for (int frame = 1; frame <= int(ring.size()) * 5 + 10; ++frame) {
        step_client_ring(*data, spawning);
        for (std::size_t index = 0; index < ring.size(); ++index)
            if (frame_of[index] < 0 && made(ring[index])) frame_of[index] = frame;
    }
    for (std::size_t index = 0; index < ring.size(); ++index) {
        if (frame_of[index] != 6 + int(index) * 5) {
            std::printf("FAIL: ring room %zu came up at frame %d, not %d\n", index, frame_of[index], 6 + int(index) * 5);
            return 1;
        }
    }

    // Per-act rings (FUN_0044c790 -> FUN_0061b920 on each act): arriving in Act 2
    // Rocky Waste keeps Act 1's ring, countdown and made count untouched, and both
    // acts step independently.
    {
        auto multi_data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
        assert(multi_data && multi_data->patched);
        const auto* act1_level = multi_data->level(d2d::rules::level_ids::kBloodMoor);
        const auto* act2_level = multi_data->level(d2d::rules::level_ids::kRockyWaste);
        assert(act1_level && !act1_level->rooms.empty() && act2_level && !act2_level->rooms.empty());
        const auto [act1_x, act1_y] = act1_level->nearest_free(float(act1_level->ds1.width()) / 2, float(act1_level->ds1.height()) / 2);
        const auto [act2_x, act2_y] = act2_level->nearest_free(float(act2_level->ds1.width()) / 2, float(act2_level->ds1.height()) / 2);
        Spawning multi = start_spawning(*multi_data, 0);
        player_moved(*multi_data, multi, *act1_level, act1_x, act1_y, true);
        const std::vector<std::pair<const Level*, std::size_t>> act1_list = multi.client_rings[0].list;   // Act 1's ring before Act 2's arrival
        assert(!act1_list.empty() && multi.client_rings[1].list.empty());
        const std::array<RoomPosition, 1> act1_only{ RoomPosition{ act1_level, act1_x, act1_y } };
        for (int step = 0; step < 3; ++step) step_client_ring(*multi_data, multi, act1_only);
        assert(multi.client_rings[0].made == 0 && multi.client_rings[0].countdown == 3);
        // Second player arrives in Act 2: Act 1's ring and countdown stay untouched.
        player_moved(*multi_data, multi, *act2_level, act2_x, act2_y, true);
        assert(multi.client_rings[0].list == act1_list && multi.client_rings[0].made == 0 && multi.client_rings[0].countdown == 3);
        const std::vector<std::pair<const Level*, std::size_t>> act2_list = multi.client_rings[1].list;   // a copy: the steps below change the ring
        assert(!act2_list.empty() && multi.client_rings[1].made >= 2 && multi.client_rings[1].countdown == 5);
        const std::array<RoomPosition, 2> both_acts{ RoomPosition{ act1_level, act1_x, act1_y }, RoomPosition{ act2_level, act2_x, act2_y } };
        const auto act_made = [&](const std::pair<const Level*, std::size_t>& entry) {
            const auto found = multi.levels.find(entry.first);
            return found != multi.levels.end() && std::ranges::contains(found->second.client_order, entry.second);
        };
        int act1_first = -1, act2_first = -1;
        for (int frame = 1; frame <= 8; ++frame) {
            step_client_ring(*multi_data, multi, both_acts);
            if (act1_first < 0 && act_made(act1_list.front())) act1_first = frame;
            if (act2_first < 0 && act_made(act2_list.front())) act2_first = frame;
        }
        assert(act1_first == 3 && act2_first == 6);
    }

    // Two players in the same act: the second player's player_moved does not wipe
    // the first player's depth-2 rooms, and step_client_ring retains their union
    // and prunes rooms that fall past depth 2 when a player leaves.
    {
        auto same_data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
        assert(same_data && same_data->patched);
        const auto* moor_level = same_data->level(d2d::rules::level_ids::kBloodMoor);
        const auto* plains_level = same_data->level(d2d::rules::level_ids::kColdPlains);
        assert(moor_level && !moor_level->rooms.empty() && plains_level && !plains_level->rooms.empty());
        const auto [moor_x, moor_y] = moor_level->nearest_free(float(moor_level->ds1.width()) / 2, float(moor_level->ds1.height()) / 2);
        const auto [plains_x, plains_y] = plains_level->nearest_free(float(plains_level->ds1.width()) / 2, float(plains_level->ds1.height()) / 2);
        Spawning same_act = start_spawning(*same_data, 0);
        player_moved(*same_data, same_act, *moor_level, moor_x, moor_y, true);
        const std::vector<std::pair<const Level*, std::size_t>> moor_ring = same_act.client_rings[0].list;   // the moor's ring before the second player's move
        assert(!moor_ring.empty());
        player_moved(*same_data, same_act, *plains_level, plains_x, plains_y, true);
        const auto plains_first = near_rooms(*same_data, *plains_level, plains_x, plains_y);
        for (const auto& entry : moor_ring) {
            const bool in_plains_depth1 = std::ranges::contains(plains_first, std::pair{ entry.first, int(entry.second) });
            assert(in_plains_depth1 || std::ranges::contains(same_act.client_rings[0].list, entry));
        }
        const std::array<RoomPosition, 2> both_in_act1{ RoomPosition{ moor_level, moor_x, moor_y }, RoomPosition{ plains_level, plains_x, plains_y } };
        step_client_ring(*same_data, same_act, both_in_act1);
        assert(same_act.client_rings[0].list.size() >= moor_ring.size());
        // Leaving Blood Moor prunes rooms that are no longer depth 2 for Cold Plains.
        const std::array<RoomPosition, 1> plains_only{ RoomPosition{ plains_level, plains_x, plains_y } };
        step_client_ring(*same_data, same_act, plains_only);
        assert(std::ranges::any_of(moor_ring, [&](const auto& entry) {
            return !std::ranges::contains(same_act.client_rings[0].list, entry);
        }));
        for (const auto& entry : same_act.client_rings[0].list)
            assert(!std::ranges::contains(plains_first, std::pair{ entry.first, int(entry.second) }));
    }

    std::printf("OK: %zu rooms past the near list, per-act and multi-player rings (FUN_0061b390, FUN_0061b920)\n", ring.size());
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
