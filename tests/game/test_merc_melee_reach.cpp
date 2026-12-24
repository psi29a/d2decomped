// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d merc melee reach (FUN_00622c40) and its use in
// FUN_005e5050 (Fight::merc_turn):
// - Enforces 0x804 sight-line check for plain monsters (bypassed at apart <= 0).
// - Grants +8 tentacle/watcher reach (strict < melee_rng + 8, bypassing 0x804)
//   for BaseId 0x102 / 0x105 via mon_bin.
// - Bounds-checks merc_target, merc->type, and target.type; uses mode-only
//   liveness (!gone && !DT && !DD) on melee blows and chase stops.
// Zero-MPQ regression test using d2d::test::TestData.

#include <ai/units.hpp>
#include <character.hpp>
#include <cues.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <loot.hpp>
#include <melee_reach.hpp>
#include <monsters.hpp>
#include <npc.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <test_data.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct ReachCase {
    int kind;
    int target_cls;
    int merc_size;
    int target_size;
    int melee_rng;
    int dx;
    int dy;
    int wall804;
    int extra;
    int want_val;
    const char* name;
};

constexpr ReachCase kCases[] = {
#include "../merc_melee_reach_cases.inc"
};

constexpr int kKindDirect = 0;

constexpr int kActAttack = 2;
constexpr int kActChase = 3;

constexpr int kMercRow = 10;
constexpr int kPlainRow = 11;
constexpr int kWatcherBin = 0x102;
constexpr int kTentacleBin = 0x105;
constexpr int kWatcherVarRow = 20;
constexpr int kTentacleVarRow = 21;
constexpr int kRowLimit = 0x120;

constexpr int kMercX = 50;
constexpr int kMercY = 50;
constexpr std::uint32_t kNowMs = 40000;

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }

Level make_level(int wall804, int dx, int merc_size) {
    Level level;
    level.id = 2;
    level.ds1 = d2d::ds1::Map(40, 40, 1, 1);
    level.walk.assign(std::size_t(40 * 5 * 40 * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 40, .height = 40 });
    if (wall804) {
        // Vertical 0x800 barrier at sight_blocked()'s ray start (from_x + min(size1, 2)):
        // blocks 0x804 melee reach without hiding the target from second_target() (0x04),
        // and stays short enough for set_off() to path around during RN chases.
        const int wall_x = kMercX + (dx > 0 ? std::min(merc_size, 2) : 1);
        const int width = level.ds1.width() * 5;
        for (int row_y = kMercY - 1; row_y <= kMercY + 1; ++row_y) {
            level.walk[std::size_t(row_y) * std::size_t(width) + std::size_t(wall_x)] = 0x0800u;
        }
    }
    return level;
}

d2d::test::TestData make_fixture(int merc_size, int target_size, int melee_rng, int bin_watcher, int bin_tentacle, bool empty_bin = false, std::size_t bin_len = kRowLimit) {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    if (!empty_bin) {
        data.mon_bin.resize(bin_len);
        for (std::size_t idx = 0; idx < bin_len; ++idx) data.mon_bin[idx] = idx;
        if (kWatcherBin < bin_len && bin_watcher >= 0) data.mon_bin[kWatcherBin] = std::size_t(bin_watcher);
        if (kTentacleBin < bin_len && bin_tentacle >= 0) data.mon_bin[kTentacleBin] = std::size_t(bin_tentacle);
    }
    data.monsters.types.resize(kRowLimit);
    data.mon_npc.resize(kRowLimit);
    fixture.mon_level(1, 100, 10, 10, 10);
    d2d::rules::Hireling hireling;
    hireling.version = 100;
    hireling.id = 0;
    hireling.level = 1;
    hireling.default_chance = 100;
    data.rules.hirelings.push_back(hireling);

    auto init_mon = [&](int row, const char* mon_id, int base, int size_x, int rng_val, int aip1 = 0) {
        auto& type = fixture.monster(row, mon_id, base);
        type.size = size_x;
        type.melee_rng = rng_val;
        type.can_walk = true;
        type.velocity = 6;
        type.threat = 10;
        type.diff[0].aip = { aip1, 0, 0, 0, 0, 0, 0, 0 };
        data.mon_npc[std::size_t(row)].id = mon_id;
        data.mon_npc[std::size_t(row)].hc_idx = row == kMercRow ? 0x152 : row;
        data.mon_npc[std::size_t(row)].size_x = size_x;
        data.mon_npc[std::size_t(row)].size_y = size_x;
        data.mon_npc[std::size_t(row)].shape = UnitShape::monster(size_x, false, false, false);
    };

    const int eff_watcher = bin_watcher >= 0 ? bin_watcher : kWatcherBin;
    const int eff_tentacle = bin_tentacle >= 0 ? bin_tentacle : kTentacleBin;
    init_mon(kMercRow, "act2hire", kMercRow, merc_size, melee_rng, 100);
    init_mon(kPlainRow, "plain_mon", kPlainRow, target_size, 1);
    init_mon(kWatcherBin, "watcher_direct", eff_watcher, target_size, 1);
    init_mon(kTentacleBin, "tentacle_direct", eff_tentacle, target_size, 1);
    init_mon(kWatcherVarRow, "watcher_var", eff_watcher, target_size, 1);
    init_mon(kTentacleVarRow, "tentacle_var", eff_tentacle, target_size, 1);
    return fixture;
}

void run_case(const ReachCase& row) {
    d2d::test::TestData fixture = make_fixture(row.merc_size, row.target_size, row.melee_rng, kWatcherBin, kTentacleBin);
    auto& data = fixture.data;
    const Level level = make_level(row.wall804, row.dx, row.merc_size);

    if (row.kind == kKindDirect) {
        const auto* target_type = row.target_cls >= 0 && std::size_t(row.target_cls) < data.monsters.types.size()
                                ? &data.monsters.types[std::size_t(row.target_cls)] : nullptr;
        const int target_size = target_type ? target_type->size : 0;
        const int target_base = target_type ? target_type->base : -1;
        const int watcher_base = int(data.mon_bin[kWatcherBin]);
        const int tentacle_base = int(data.mon_bin[kTentacleBin]);
        const bool tentacle = target_base >= 0 && (target_base == watcher_base || target_base == tentacle_base);
        const auto wall804 = [&](int at_x, int at_y) { return level.blocked(subtile_center(at_x), subtile_center(at_y), 0x804); };
        const bool reachable = d2d::rules::melee_reach(
            d2d::rules::unit_distance(row.dx, row.dy, row.merc_size, target_size),
            row.melee_rng, tentacle, row.extra,
            [&] { return d2d::rules::sight_blocked(kMercX, kMercY, row.merc_size, kMercX + row.dx, kMercY + row.dy, target_size, wall804); });
        if (int(reachable) != row.want_val) {
            std::fprintf(stderr, "FAIL %s: reachable=%d want=%d apart=%d\n",
                         row.name, int(reachable), row.want_val,
                         d2d::rules::unit_distance(row.dx, row.dy, row.merc_size, target_size));
            assert(false);
        }
        return;
    }

    // Kind 1: replay through real Fight::merc_turn().
    const Level* level_ptr = &level;
    d2d::rules::Rng random{ 7 };
    Cues cues;
    cues.game_data = &data;
    Loot loot{ &data, level_ptr, random, cues };
    Fight fight{ &data, level_ptr, random, loot, cues };
    fight.mon_level = &level;

    Fight::Hero hero;
    hero.id = 1;
    hero.player.x = subtile_center(kMercX);
    hero.player.y = subtile_center(kMercY);
    hero.character.header.status = 0x20;                        // the expansion rows
    hero.character.header.merc_type = 0;
    hero.merc_npc = &data.mon_npc[kMercRow];
    hero.merc_st.level = 50;
    hero.merc_st.life = 500;
    hero.merc_st.str = 100;
    hero.merc_st.dex = 100;
    hero.merc_st.dmg_min = 10;
    hero.merc_st.dmg_max = 20;
    auto& merc = hero.merc.emplace();
    merc.type = kMercRow;
    merc.mode = "NU";
    merc.hit_points = 500;
    merc.unit.x = subtile_center(kMercX);
    merc.unit.y = subtile_center(kMercY);
    merc.unit.shape = data.mon_npc[kMercRow].shape;
    merc.seed.low = 0;
    merc.seed.high = 0;
    merc.next_act = kNowMs;
    fight.heroes = { &hero };
    fight.act_as(hero);

    d2d::rules::Rng spawn{ 0x5eed };
    Monster target;
    target.id = 2;
    target.type = row.target_cls;
    target.mode = "NU";
    target.hit_points = 100;
    target.stats.hit_points = 100;
    target.align = 0;
    target.killable = true;
    target.unit.x = subtile_center(kMercX + row.dx);
    target.unit.y = subtile_center(kMercY + row.dy);
    target.unit.shape = UnitShape::monster(std::max(row.target_size, 1), false, false, false);
    target.seed = spawn;
    fight.monsters.push_back(std::move(target));

    const Crowd crowd;
    fight.merc_turn(kNowMs, 0.04f, crowd, false);

    // Note: second_target() skips monsters with OOB type, so for OOB target_cls verify the
    // direct reach result as well; for valid targets, assert Fight::merc_turn() chose attack vs chase.
    if (row.target_cls >= 0 && std::size_t(row.target_cls) < data.monsters.types.size()) {
        const int got_act = merc.mode == "A1" ? kActAttack : (merc.mode == "RN" ? kActChase : 0);
        if (got_act != row.want_val) {
            std::fprintf(stderr, "FAIL %s: mode=%.*s got_act=%d want=%d\n", row.name, int(merc.mode.size()), merc.mode.data(), got_act, row.want_val);
            assert(false);
        }
    } else {
        const auto wall804 = [&](int at_x, int at_y) { return level.blocked(subtile_center(at_x), subtile_center(at_y), 0x804); };
        const bool reachable = d2d::rules::melee_reach(
            d2d::rules::unit_distance(row.dx, row.dy, row.merc_size, 0),
            row.melee_rng, false, row.extra,
            [&] { return d2d::rules::sight_blocked(kMercX, kMercY, row.merc_size, kMercX + row.dx, kMercY + row.dy, 0, wall804); });
        const int got_act = reachable ? kActAttack : kActChase;
        assert(got_act == row.want_val);
    }
}

void run_extra_checks() {
    // 1) Shifted mon_bin resolves tentacle BaseId via mon_bin[0x105]; short/empty mon_bin stay safe.
    auto check_bin = [](int bin_tentacle, bool empty_bin, std::size_t bin_len, int target_row, bool want_attack) {
        d2d::test::TestData fixture = make_fixture(2, 2, 0, kWatcherBin, bin_tentacle, empty_bin, bin_len);
        auto& data = fixture.data;
        const Level level = make_level(1, 4, 2);
        const Level* level_ptr = &level;
        d2d::rules::Rng random{ 7 };
        Cues cues;
        cues.game_data = &data;
        Loot loot{ &data, level_ptr, random, cues };
        Fight fight{ &data, level_ptr, random, loot, cues };
        fight.mon_level = &level;
        Fight::Hero hero;
        hero.id = 1;
        hero.player.x = subtile_center(kMercX);
        hero.player.y = subtile_center(kMercY);
        hero.character.header.status = 0x20;                        // the expansion rows
        hero.character.header.merc_type = 0;
        hero.merc_npc = &data.mon_npc[kMercRow];
        hero.merc_st.level = 50;
        hero.merc_st.life = 500;
        hero.merc_st.str = 100;
        hero.merc_st.dex = 100;
        auto& merc = hero.merc.emplace();
        merc.type = kMercRow;
        merc.mode = "NU";
        merc.hit_points = 500;
        merc.unit.x = subtile_center(kMercX);
        merc.unit.y = subtile_center(kMercY);
        merc.unit.shape = data.mon_npc[kMercRow].shape;
        merc.seed.low = 0;
        merc.seed.high = 0;
        merc.next_act = kNowMs;
        fight.heroes = { &hero };
        fight.act_as(hero);

        Monster target;
        target.id = 2;
        target.type = target_row;
        target.mode = "NU";
        target.hit_points = 100;
        target.stats.hit_points = 100;
        target.align = 0;
        target.killable = true;
        target.unit.x = subtile_center(kMercX + 4);
        target.unit.y = subtile_center(kMercY);
        target.unit.shape = UnitShape::monster(2, false, false, false);
        fight.monsters.push_back(std::move(target));

        const Crowd crowd;
        fight.merc_turn(kNowMs, 0.04f, crowd, false);
        const bool attacked = merc.mode == "A1";
        assert(attacked == want_attack);
    };
    check_bin(42, false, kRowLimit, kTentacleVarRow, true);   // shifted mon_bin[0x105] = 42
    check_bin(-1, false, 0x20, kTentacleBin, false);         // short mon_bin -> -1, must NOT match -1 == -1
    check_bin(-1, true, 0, kTentacleBin, true);              // empty mon_bin falls back to 0x105

    // 2) OOB actor->merc_target and OOB actor->merc->type do not crash.
    {
        d2d::test::TestData fixture = make_fixture(2, 2, 2, kWatcherBin, kTentacleBin);
        auto& data = fixture.data;
        const Level level = make_level(0, 2, 2);
        const Level* level_ptr = &level;
        d2d::rules::Rng random{ 7 };
        Cues cues;
        cues.game_data = &data;
        Loot loot{ &data, level_ptr, random, cues };
        Fight fight{ &data, level_ptr, random, loot, cues };
        fight.mon_level = &level;
        Fight::Hero hero;
        hero.id = 1;
        hero.player.x = subtile_center(kMercX);
        hero.player.y = subtile_center(kMercY);
        hero.merc_npc = &data.mon_npc[kMercRow];
        hero.merc_target = 99;   // OOB target index
        auto& merc = hero.merc.emplace();
        merc.type = 999;         // OOB merc type
        merc.mode = "RN";
        merc.hit_points = 500;
        merc.unit.x = subtile_center(kMercX);
        merc.unit.y = subtile_center(kMercY);
        merc.unit.shape = UnitShape::monster(2, false, false, false);
        hero.merc_chase = true;
        fight.heroes = { &hero };
        fight.act_as(hero);
        const Crowd crowd;
        fight.merc_turn(kNowMs, 0.04f, crowd, false);
        assert(!hero.merc_chase && hero.merc_target == -1);
    }

    // 3) Mode-only liveness during chase stop: hp==0 in NU keeps chasing; DT stops chasing.
    for (const bool is_dt : { false, true }) {
        d2d::test::TestData fixture = make_fixture(2, 2, 2, kWatcherBin, kTentacleBin);
        auto& data = fixture.data;
        const Level level = make_level(0, 10, 2);
        const Level* level_ptr = &level;
        d2d::rules::Rng random{ 7 };
        Cues cues;
        cues.game_data = &data;
        Loot loot{ &data, level_ptr, random, cues };
        Fight fight{ &data, level_ptr, random, loot, cues };
        fight.mon_level = &level;
        Fight::Hero hero;
        hero.id = 1;
        hero.player.x = subtile_center(kMercX);
        hero.player.y = subtile_center(kMercY);
        hero.merc_npc = &data.mon_npc[kMercRow];
        hero.merc_target = 0;
        hero.merc_chase = true;
        auto& merc = hero.merc.emplace();
        merc.type = kMercRow;
        merc.mode = "RN";
        merc.hit_points = 500;
        merc.unit.x = subtile_center(kMercX);
        merc.unit.y = subtile_center(kMercY);
        merc.unit.shape = UnitShape::monster(2, false, false, false);
        merc.unit.path.emplace_back(subtile_center(kMercX + 1), subtile_center(kMercY));
        merc.unit.walking = true;
        fight.heroes = { &hero };
        fight.act_as(hero);

        Monster target;
        target.id = 2;
        target.type = kPlainRow;
        target.mode = is_dt ? "DT" : "NU";
        target.hit_points = 0;
        target.unit.x = subtile_center(kMercX + 20);
        target.unit.y = subtile_center(kMercY);
        target.unit.shape = UnitShape::monster(2, false, false, false);
        fight.monsters.push_back(std::move(target));

        const Crowd crowd;
        fight.merc_turn(kNowMs, 0.04f, crowd, false);
        assert(hero.merc_chase == !is_dt);
    }
}

}  // namespace

int main() try {
    int direct_count = 0;
    int merc_count = 0;
    for (const auto& row : kCases) {
        run_case(row);
        if (row.kind == kKindDirect) ++direct_count;
        else ++merc_count;
    }
    run_extra_checks();
    std::printf("test_merc_melee_reach: ok (%d direct + %d merc think oracle cases + 3 behavioral checks)\n",
                direct_count, merc_count);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_merc_melee_reach: %s\n", error.what());
    return 1;
}
