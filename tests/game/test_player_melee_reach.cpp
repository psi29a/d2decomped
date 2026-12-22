// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d player melee reach (FUN_00622c40) and target moving bonus
// (FUN_00622dc0 -> FUN_00622d00) fidelity regression test:
// - Fight::melee_reach_to and Fight::in_reach resolve BaseId via mon_bin with
//   empty-mon_bin fallback and bounds-check monster type indices
// - Sub-tier monsters inherit vulture (0x6e) S1/S2 moving bonus and watcher (0x102)
//   / tentacle (0x105) < range + 8 reach + 0x804 sight bypass
// - Fight::melee_reach_to treats mode "WL" and "RN" as moving even when unit.walking is false
// - Fight::next_target and Fight::engage bounds-check actor->attack_mon
// - Fight::in_reach uses d2d::rules::melee_reach
// Zero-MPQ regression test using d2d::test::TestData.

#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct ReachOracleCase {
    int kind;
    int cls;
    int mode;
    int apart;
    int weapon_range;
    int wall_blocked;
    int extra_override;
    int want_ret;
    const char* name;
};

constexpr ReachOracleCase kCases[] = {
#include "../player_melee_reach_cases.inc"
};

constexpr int kKindMoving = 0;
constexpr int kKindReach = 1;

constexpr int kModeDt = 0;
constexpr int kModeWl = 2;
constexpr int kModeS1 = 8;
constexpr int kModeS2 = 9;
constexpr int kModeS3 = 10;
constexpr int kModeRn = 15;

constexpr int kClsVulture1 = 0x6E;
constexpr int kClsVultureSub = 20;
constexpr int kClsWatcher1 = 0x102;
constexpr int kClsWatcherSub = 21;
constexpr int kClsTentacle1 = 0x105;
constexpr int kClsTentacleSub = 22;
constexpr std::size_t kTableSize = 0x1B0;

constexpr int kPlayerSubX = 10;
constexpr int kPlayerSubY = 10;
constexpr int kLevelTiles = 20;
constexpr int kLevelSubtiles = kLevelTiles * 5;

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }

std::string_view mode_name(int mode) {
    switch (mode) {
        case kModeDt: return "DT";
        case kModeWl: return "WL";
        case kModeS1: return "S1";
        case kModeS2: return "S2";
        case kModeS3: return "S3";
        case kModeRn: return "RN";
        default: return "NU";
    }
}

void init_data(GameData& data, bool empty_bin = false) {
    data.monsters.types.resize(kTableSize);
    data.mon_bin.clear();
    if (!empty_bin) {
        data.mon_bin.resize(kTableSize);
        for (std::size_t idx = 0; idx < kTableSize; ++idx) data.mon_bin[idx] = idx;
    }
    for (std::size_t idx = 0; idx < kTableSize; ++idx) {
        auto& info = data.monsters.types[idx];
        info.id = "mon";
        info.base = int(idx);
        info.size = 2;
        info.killable = true;
        info.threat = 10;
    }
    data.monsters.types[kClsVultureSub].base = kClsVulture1;
    data.monsters.types[kClsWatcherSub].base = kClsWatcher1;
    data.monsters.types[kClsTentacleSub].base = kClsTentacle1;

    // Weapon bases for range_adder = 0, 2, and 4.
    d2d::rules::ItemType weap_type;
    data.rules.types["weap"] = weap_type;
    for (const auto& [code, range] : std::vector<std::pair<std::string, int>>{ { "sw0", 0 }, { "sw2", 2 }, { "sw4", 4 } }) {
        d2d::rules::ItemInfo info;
        info.kind = 2;
        info.type = "weap";
        info.range_adder = range;
        data.rules.item_info[code] = info;
    }
}

Level make_open_level() {
    Level level;
    level.id = d2d::rules::level_ids::kBloodMoor;
    level.ds1 = d2d::ds1::Map(kLevelTiles, kLevelTiles, 1, 1);
    level.walk.assign(std::size_t(kLevelSubtiles * kLevelSubtiles), std::uint16_t(0));
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kLevelTiles, .height = kLevelTiles });
    return level;
}

void set_wall(Level& level, int sub_x, int sub_y, std::uint16_t word) {
    level.walk[std::size_t(sub_y * kLevelSubtiles + sub_x)] = word;
}

void equip_weapon(Fight::Hero& actor, const char* code) {
    actor.character.items.clear();
    if (!code) return;
    d2d::d2s::Item weapon;
    weapon.code = code;
    weapon.location = d2d::d2s::item_location::kEquipped;
    weapon.slot = d2d::d2s::body_location::kRightArm;
    weapon.flags = 0;
    actor.character.items.push_back(weapon);
}

const char* weapon_for_range(int range) {
    if (range == 2) return "sw2";
    if (range == 4) return "sw4";
    return "sw0";
}

std::pair<int, int> offset_for_apart(int target_apart, int target_size) {
    for (int dy = 0; dy <= 8; ++dy) {
        for (int dx = 0; dx <= 25; ++dx) {
            if (d2d::rules::unit_distance(dx, dy, 2, target_size) == target_apart) return { dx, dy };
        }
    }
    std::fprintf(stderr, "no (dx, dy) for apart=%d size=%d\n", target_apart, target_size);
    assert(false && "no (dx, dy) matched requested unit_distance");
    return { 0, 0 };
}

Monster make_target(int id, int cls, int mode, int sub_x, int sub_y) {
    Monster mon;
    mon.id = id;
    mon.type = cls;
    mon.mode = mode_name(mode);
    mon.hit_points = 20;
    mon.stats.hit_points = 20;
    mon.killable = true;
    mon.unit.x = subtile_center(sub_x);
    mon.unit.y = subtile_center(sub_y);
    return mon;
}

std::pair<int, int> replay_oracle_cases(Fight& fight, Level& level, const GameData& data) {
    int replayed = 0;
    int skipped = 0;
    for (const auto& row : kCases) {
        std::ranges::fill(level.walk, std::uint16_t(0));
        fight.monsters.clear();
        const int target_size = (row.cls >= 0 && std::size_t(row.cls) < data.monsters.types.size())
                                    ? data.monsters.types[std::size_t(row.cls)].size
                                    : 0;

        if (row.kind == kKindMoving) {
            // Observe FUN_00622dc0 bonus through Fight::melee_reach_to at apart == 2 with weapon range 0:
            // blow == false, allow_moving == true reaches iff extra == 1.
            equip_weapon(*fight.actor, "sw0");
            const auto [delta_x, delta_y] = offset_for_apart(2, target_size);
            const Monster mon = make_target(1, row.cls, row.mode, kPlayerSubX + delta_x, kPlayerSubY + delta_y);
            const bool got = fight.melee_reach_to(mon, false, true);
            assert(got == (row.want_ret != 0));
            ++replayed;
        } else if (row.kind == kKindReach) {
            equip_weapon(*fight.actor, weapon_for_range(row.weapon_range));
            const auto [delta_x, delta_y] = offset_for_apart(row.apart, target_size);
            if (row.wall_blocked && (delta_x > 0 || delta_y > 0)) {
                // Place a 0x800 wall across the midpoint column so sight_blocked(0x804) fires cleanly.
                const int wall_x = kPlayerSubX + delta_x / 2;
                for (int wy = kPlayerSubY; wy <= kPlayerSubY + delta_y; ++wy) set_wall(level, wall_x, wy, 0x800);
            }
            const Monster mon = make_target(1, row.cls, row.mode, kPlayerSubX + delta_x, kPlayerSubY + delta_y);
            const bool blow = row.extra_override == 1;
            const bool allow_moving = row.extra_override != 0;
            const bool got = fight.melee_reach_to(mon, blow, allow_moving);
            assert(got == (row.want_ret != 0));
            ++replayed;
        }
    }
    return { replayed, skipped };
}

void run_behavioral_checks() {
    Level level = make_open_level();

    // 1. Remapped mon_bin for watcher (0x102), tentacle (0x105), and vulture (0x6e).
    {
        d2d::test::TestData fixtures;
        auto& data = fixtures.data;
        init_data(data);
        data.mon_bin[0x102] = 50;
        data.mon_bin[0x105] = 51;
        data.mon_bin[0x6E] = 52;
        data.monsters.types[50].base = 50;
        data.monsters.types[51].base = 51;
        data.monsters.types[52].base = 52;
        data.monsters.types[60].base = 50;  // sub-tier watcher
        data.monsters.types[61].base = 51;  // sub-tier tentacle
        data.monsters.types[62].base = 52;  // sub-tier vulture

        World world(&data, -1, -1);
        world.level = &level;
        world.fight.enter(&level);
        world.actor->player.x = subtile_center(kPlayerSubX);
        world.actor->player.y = subtile_center(kPlayerSubY);
        equip_weapon(*world.actor, "sw4");  // range 4 => outer radius 8 in in_reach

        // Sub-tier watcher (60) and tentacle (61) bypass 0x800 wall at apart == 7 (offset chosen inside radius 8).
        const auto [dx7, dy7] = offset_for_apart(7, 2);
        std::ranges::fill(level.walk, std::uint16_t(0));
        for (int wy = kPlayerSubY; wy <= kPlayerSubY + dy7; ++wy) set_wall(level, kPlayerSubX + 2, wy, 0x800);  // blocks 0x804, not 0x04
        const Monster sub_watcher = make_target(1, 60, 1, kPlayerSubX + dx7, kPlayerSubY + dy7);
        const Monster sub_tentacle = make_target(2, 61, 1, kPlayerSubX + dx7, kPlayerSubY + dy7);
        const Monster raw_watcher = make_target(3, kClsWatcher1, 1, kPlayerSubX + dx7, kPlayerSubY + dy7);
        assert(world.fight.melee_reach_to(sub_watcher, false, true));
        assert(world.fight.melee_reach_to(sub_tentacle, false, true));
        assert(!world.fight.melee_reach_to(raw_watcher, false, true));

        world.fight.monsters = { sub_watcher, sub_tentacle, raw_watcher };
        const auto reached = world.fight.in_reach();
        assert((reached == std::vector<int>{ 0, 1 }));

        // Sub-tier vulture (62) in S1/S2 gets +1 moving bonus; raw 0x6e does not.
        std::ranges::fill(level.walk, std::uint16_t(0));
        equip_weapon(*world.actor, "sw0");
        const auto [dx2, dy2] = offset_for_apart(2, 2);
        const Monster sub_vulture_s1 = make_target(4, 62, kModeS1, kPlayerSubX + dx2, kPlayerSubY + dy2);
        const Monster sub_vulture_s2 = make_target(5, 62, kModeS2, kPlayerSubX + dx2, kPlayerSubY + dy2);
        const Monster raw_vulture_s1 = make_target(6, kClsVulture1, kModeS1, kPlayerSubX + dx2, kPlayerSubY + dy2);
        assert(world.fight.melee_reach_to(sub_vulture_s1, false, true));
        assert(!world.fight.melee_reach_to(sub_vulture_s1, false, false));
        assert(world.fight.melee_reach_to(sub_vulture_s2, false, true));
        assert(!world.fight.melee_reach_to(raw_vulture_s1, false, true));
    }

    // 2. Short mon_bin returns -1 (does not fall back to raw 0x6e / 0x102 / 0x105).
    {
        d2d::test::TestData fixtures;
        auto& data = fixtures.data;
        init_data(data);
        data.mon_bin.assign(5, 0);
        World world(&data, -1, -1);
        world.level = &level;
        world.fight.enter(&level);
        world.actor->player.x = subtile_center(kPlayerSubX);
        world.actor->player.y = subtile_center(kPlayerSubY);
        equip_weapon(*world.actor, "sw0");
        std::ranges::fill(level.walk, std::uint16_t(0));
        const auto [dx2, dy2] = offset_for_apart(2, 2);
        const auto [dx7, dy7] = offset_for_apart(7, 2);
        for (int wy = kPlayerSubY; wy <= kPlayerSubY + dy7; ++wy) set_wall(level, kPlayerSubX + 2, wy, 0x800);
        assert(!world.fight.melee_reach_to(make_target(1, kClsVulture1, kModeS1, kPlayerSubX + dx2, kPlayerSubY + dy2), false, true));
        assert(!world.fight.melee_reach_to(make_target(2, kClsWatcher1, 1, kPlayerSubX + dx7, kPlayerSubY + dy7), false, true));
        assert(!world.fight.melee_reach_to(make_target(3, kClsTentacle1, 1, kPlayerSubX + dx7, kPlayerSubY + dy7), false, true));
    }

    // 3. Empty mon_bin falls back to raw IDs for BaseId matching.
    {
        d2d::test::TestData fixtures;
        auto& data = fixtures.data;
        init_data(data, true);
        World world(&data, -1, -1);
        world.level = &level;
        world.fight.enter(&level);
        world.actor->player.x = subtile_center(kPlayerSubX);
        world.actor->player.y = subtile_center(kPlayerSubY);
        equip_weapon(*world.actor, "sw0");
        std::ranges::fill(level.walk, std::uint16_t(0));
        const auto [dx2, dy2] = offset_for_apart(2, 2);
        const auto [dx7, dy7] = offset_for_apart(7, 2);
        assert(world.fight.melee_reach_to(make_target(1, kClsVultureSub, kModeS1, kPlayerSubX + dx2, kPlayerSubY + dy2), false, true));
        for (int wy = kPlayerSubY; wy <= kPlayerSubY + dy7; ++wy) set_wall(level, kPlayerSubX + 2, wy, 0x800);
        assert(world.fight.melee_reach_to(make_target(2, kClsWatcherSub, 1, kPlayerSubX + dx7, kPlayerSubY + dy7), false, true));
        assert(world.fight.melee_reach_to(make_target(3, kClsTentacleSub, 1, kPlayerSubX + dx7, kPlayerSubY + dy7), false, true));
    }

    // 4. OOB monster types and OOB actor->attack_mon in next_target / engage / in_reach are safe.
    {
        d2d::test::TestData fixtures;
        auto& data = fixtures.data;
        init_data(data);
        World world(&data, -1, -1);
        world.level = &level;
        world.fight.enter(&level);
        world.actor->player.x = subtile_center(kPlayerSubX);
        world.actor->player.y = subtile_center(kPlayerSubY);
        equip_weapon(*world.actor, "sw0");
        std::ranges::fill(level.walk, std::uint16_t(0));
        world.fight.monsters = {
            make_target(1, -1, 1, kPlayerSubX + 1, kPlayerSubY),
            make_target(2, int(kTableSize), 1, kPlayerSubX + 1, kPlayerSubY),
            make_target(3, 999, 1, kPlayerSubX + 1, kPlayerSubY),
        };
        const auto reached = world.fight.in_reach();
        assert(reached.size() == 3);  // size 0 => apart 0 => melee_reach returns true safely

        world.actor->attack_mon = 999;
        assert(!world.fight.next_target());
        assert(!world.fight.engage(1000).has_value());
        assert(world.actor->attack_mon == -1);
    }
}

}  // namespace

int main() try {
    d2d::test::TestData fixtures;
    auto& data = fixtures.data;
    init_data(data);
    Level level = make_open_level();
    World world(&data, -1, -1);
    world.level = &level;
    world.fight.enter(&level);
    world.actor->player.x = subtile_center(kPlayerSubX);
    world.actor->player.y = subtile_center(kPlayerSubY);

    const auto [replayed, skipped] = replay_oracle_cases(world.fight, level, data);
    assert(replayed == 36 && skipped == 0 && replayed + skipped == int(std::size(kCases)));
    run_behavioral_checks();
    std::printf("test_player_melee_reach: ok (%d replayed, %d skipped, 4 behavioral checks)\n", replayed, skipped);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_player_melee_reach: %s\n", error.what());
    return 1;
}
