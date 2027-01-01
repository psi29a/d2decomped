// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Spawn nest laying-spot clearance (FUN_005fd350 -> ObjectRooms::fits in objgroups.cpp)
// against Game.exe 1.14d:
// - Maps BaseId 0x210 (minionspawner1 / evilhut) alongside 0xce, 0xe4, 0x14e through
//   game_data.mon_bin so Expansion-shifted LoD row 529 matches and non-nest row 528 does not.
// - Exercises FUN_005b2a00's skip_vile == 1 path end-to-end through room_pack() without MPQs.

#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_builder.hpp>
#include <level_ids.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <spawning.hpp>
#include <test_data.hpp>
#include <txt.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>
#include <span>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct ObjgroupsNestCase {
    int unit_cls;
    int skip_vile;
    int probe_x;
    int probe_y;
    int room_ok;
    int blocked_mask;
    int want_ok;
    int want_x;
    int want_y;
    int want_mask;
};

constexpr ObjgroupsNestCase kOracleCases[] = {
#include "../objgroups_nest_cases.inc"
};

constexpr int kRowLimit = 560;
constexpr int kTiles = 6;
constexpr int kSubtiles = kTiles * 5;
constexpr int kSpotX = 12;
constexpr int kSpotY = 12;

int d2d_row(int raw_cls) { return raw_cls >= 410 ? raw_cls + 1 : raw_cls; }

d2d::txt::Table make_table(const std::string& text) {
    return d2d::txt::Table(std::as_bytes(std::span(text.data(), text.size())));
}

std::uint32_t find_spot_seed(int room_tiles_x, int room_tiles_w) {
    const int room_x = room_tiles_x * 5 + 1;
    const int span = room_tiles_x * 5 + room_tiles_w * 5 - room_x;
    for (std::uint32_t candidate = 1; candidate < 100000; ++candidate) {
        d2d::rules::Rng rng{ candidate };
        const int draw_x = rng(span) + room_x;
        const int draw_y = rng(span) + room_x;
        if (draw_x == kSpotX && draw_y == kSpotY) return candidate;
    }
    assert(false && "no seed found for test spot");
    return 1;
}

void build_lod_data(d2d::test::TestData& fixture) {
    auto& data = fixture.data;
    data.mon_bin.assign(545, 0);
    for (int idx = 0; idx < 545; ++idx) data.mon_bin[std::size_t(idx)] = std::size_t(d2d_row(idx));
    data.monsters.types.resize(kRowLimit);

    auto define_type = [&](int raw_cls, const std::string& id, int raw_base) {
        const int row_id = d2d_row(raw_cls);
        auto& type = fixture.monster(row_id, id, d2d_row(raw_base));
        type.size = 2;
        type.min_grp = 1;
        type.max_grp = 1;
        type.spawn_col = 0;
        type.footprint = true;
    };

    define_type(0xCE, "nest_ce", 0xCE);
    define_type(0xE4, "nest_e4", 0xE4);
    define_type(0x12A, "vilemother", 0x12A);
    define_type(0x14E, "nest_14e", 0x14E);
    define_type(0x20F, "plain_528", 0x20F);       // row 528 on LoD, NOT BaseId 0x210
    define_type(0x210, "evilhut", 0x210);         // row 529 on LoD -> BaseId 0x210
    define_type(0x211, "plain_530", 0x211);       // row 530 on LoD
    define_type(540, "evilhut_var", 0x210);       // variant class sharing BaseId 0x210

    auto builder = std::make_shared<GameData::LevelBuilder>();
    builder->levels = make_table("Id\tThemes\tWarpDist\tPosition\n110\t0\t0\t0\n");
    data.builder = std::move(builder);
}

Level make_level(bool big_room, int dx, int dy, int mask) {
    Level level{};
    level.id = d2d::rules::level_ids::kBloodyFoothills;
    level.ds1 = d2d::ds1::Map(kTiles, kTiles, 0, 0);
    level.rooms.resize(1);
    level.rooms[0] = big_room ? d2d::drlg::Outdoor::RoomSeed{ .x = 1, .y = 1, .width = 3, .height = 3 }
                              : d2d::drlg::Outdoor::RoomSeed{ .x = 2, .y = 2, .width = 1, .height = 1 };
    level.room_flags.assign(1, 0x10);
    level.walk.assign(std::size_t(kSubtiles) * std::size_t(kSubtiles), 0);
    level.tile_walk.assign(std::size_t(kSubtiles) * std::size_t(kSubtiles), 0);
    if (mask != 0) {
        const int target_x = kSpotX + dx;
        const int target_y = kSpotY + dy;
        assert(target_x >= 0 && target_x < kSubtiles && target_y >= 0 && target_y < kSubtiles);
        level.tile_walk[std::size_t(target_y) * std::size_t(kSubtiles) + std::size_t(target_x)] = std::uint16_t(mask);
    }
    return level;
}

bool try_spawn_at_spot(const GameData& data, const Level& level, int row_id, std::uint32_t seed) {
    Spawning spawning = start_spawning(data, 0);
    (void)player_moved(data, spawning, level, float(kSpotX) / 5.f, float(kSpotY) / 5.f, true);
    auto& state = spawning.levels[&level];
    state.room_seeds[0] = d2d::rules::Rng{ seed };
    const auto spawns = room_pack(data, spawning, level, 0, row_id, [&](int, int test_x, int test_y) {
        return test_x == kSpotX && test_y == kSpotY;
    });
    return !spawns.empty();
}

}   // namespace

int main() try {
    d2d::test::TestData fixture;
    build_lod_data(fixture);
    const auto& data = fixture.data;

    const std::uint32_t big_seed = find_spot_seed(1, 3);
    const std::uint32_t small_seed = find_spot_seed(2, 1);

    std::ptrdiff_t checked = 0;
    for (const auto& row : kOracleCases) {
        if (row.unit_cls == 0x12A && row.skip_vile == 0) continue;
        int dx = 2;
        int dy = 4;
        if (row.want_mask != 0) {
            dx = row.want_x - row.probe_x;
            dy = row.want_y - row.probe_y;
        }
        const Level level = make_level(row.room_ok != 0, dx, dy, row.blocked_mask);
        const std::uint32_t seed = row.room_ok ? big_seed : small_seed;
        const bool spawned = try_spawn_at_spot(data, level, d2d_row(row.unit_cls), seed);
        assert(spawned == (row.want_ok != 0));
        ++checked;
    }
    assert(checked >= 50);

    // Explicit LoD shift checks around Expansion row:
    // - row 528 (plain_528, bin 0x20f) must NOT trigger nest(2, 4, 0x3c01)
    // - row 529 (evilhut, bin 0x210) and variant 540 (base 529) MUST reject blocked (2, 4)
    {
        const Level blocked = make_level(true, 2, 4, 0x0400);
        const bool plain_ok = try_spawn_at_spot(data, blocked, d2d_row(0x20F), big_seed);
        const bool hut_ok = try_spawn_at_spot(data, blocked, d2d_row(0x210), big_seed);
        const bool variant_ok = try_spawn_at_spot(data, blocked, d2d_row(540), big_seed);
        assert(plain_ok);
        assert(!hut_ok);
        assert(!variant_ok);
    }

    // Empty mon_bin fallback uses unshifted bin id 0x210 (528).
    {
        d2d::test::TestData synth;
        auto& sdata = synth.data;
        sdata.monsters.types.resize(kRowLimit);
        auto& hut = synth.monster(528, "evilhut", 528);
        hut.size = 2;
        hut.min_grp = 1;
        hut.max_grp = 1;
        hut.footprint = true;
        auto builder = std::make_shared<GameData::LevelBuilder>();
        builder->levels = make_table("Id\tThemes\tWarpDist\tPosition\n110\t0\t0\t0\n");
        sdata.builder = std::move(builder);
        const Level blocked = make_level(true, 2, 4, 0x0400);
        const bool empty_bin_ok = try_spawn_at_spot(sdata, blocked, 528, big_seed);
        assert(!empty_bin_ok);
    }

    std::printf("test_objgroups_nest: %td FUN_005b2a00 oracle cases + LoD/empty-bin checks passed\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_objgroups_nest: %s\n", error.what());
    return 1;
}
