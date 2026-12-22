// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d Charge swing mode (FUN_005cf6b0) and monster in_melee
// reach (FUN_00622c40) BaseId fidelity regression test:
// - charge_swing() resolves BaseId via mon_bin[kDuriel] and mon_bin[0x49]
//   (with empty-mon_bin fallback) so sub-tier Claw Viper/Duriel rows swing A2
// - in_melee() bounds-checks monster.type and target.monster->type and resolves
//   BaseId via mon_bin[0x102] and mon_bin[0x105] so sub-tier tentacle/watcher
//   rows get < MeleeRng + 8 reach and 0x804 sight bypass
// - Nihlathak minion spawn bounds-checks mon_bin[0x1c5]
// Zero-MPQ regression test using d2d::test::TestData.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <spawning.hpp>
#include <test_data.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct AiBaseIdCase {
    int kind;
    int cls;
    int apart;
    int melee_rng;
    int wall_blocked;
    int want_ret;
    const char* name;
};

constexpr AiBaseIdCase kCases[] = {
#include "../ai_charge_melee_baseid_cases.inc"
};

constexpr int kKindChargeMode = 0;
constexpr int kKindInMelee = 1;

constexpr int kModeA2 = 5;

constexpr int kClsPlain = 10;
constexpr int kClsViper1 = 0x49;
constexpr int kClsViperSub = 20;
constexpr int kClsDuriel = 0xD3;
constexpr int kClsDurielSub = 21;
constexpr int kClsWatcher1 = 0x102;
constexpr int kClsWatcherSub = 22;
constexpr int kClsTentacle1 = 0x105;
constexpr int kClsTentacleSub = 23;
constexpr std::size_t kTableSize = 0x1B0;

constexpr int kSelfSubX = 10;
constexpr int kSelfSubY = 10;
constexpr int kLevelTiles = 20;
constexpr int kLevelSubtiles = kLevelTiles * 5;
constexpr std::uint32_t kNowMs = 10000;

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }

void init_data(GameData& data, bool empty_bin = false) {
    data.monsters.types.resize(kTableSize);
    data.mon_npc.resize(kTableSize);
    data.mon_bin.clear();
    if (!empty_bin) {
        data.mon_bin.resize(kTableSize);
        for (std::size_t idx = 0; idx < kTableSize; ++idx) data.mon_bin[idx] = idx;
    }
    for (std::size_t idx = 0; idx < kTableSize; ++idx) {
        auto& info = data.monsters.types[idx];
        info.id = "mon";
        info.base = int(idx);
        info.ai_name = "Zombie";
        info.size = 2;
        info.melee_rng = 0;
        info.align = 0;
        info.threat = 10;
        info.killable = true;
        info.can_walk = true;
        info.velocity = 4;
        info.diff[0].aidel = 15;
        info.diff[0].aidist = 40;
        info.diff[0].aip = { 100, 100, 0, 100, 0, 0, 0, 0 };
        data.mon_npc[idx].code = "zb";
        data.mon_npc[idx].root = "monsters";
        data.mon_npc[idx].shape.size = 2;
    }
    data.monsters.types[kClsViperSub].base = kClsViper1;
    data.monsters.types[kClsDurielSub].base = kClsDuriel;
    data.monsters.types[kClsWatcherSub].base = kClsWatcher1;
    data.monsters.types[kClsTentacleSub].base = kClsTentacle1;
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

std::pair<int, int> offset_for_apart(int target_apart, int size_a, int size_b) {
    for (int dy = 0; dy <= 8; ++dy) {
        for (int dx = 0; dx <= 25; ++dx) {
            if (d2d::rules::unit_distance(dx, dy, size_a, size_b) == target_apart) return { dx, dy };
        }
    }
    assert(false && "no (dx, dy) matched requested unit_distance");
    return { 0, 0 };
}

Monster make_mon(int id, int type, int sub_x, int sub_y, int align = 0) {
    Monster mon;
    mon.id = id;
    mon.type = type;
    mon.align = align;
    mon.mode = "NU";
    mon.hit_points = 40;
    mon.stats.hit_points = 40;
    mon.killable = true;
    mon.unit.x = subtile_center(sub_x);
    mon.unit.y = subtile_center(sub_y);
    return mon;
}

Foe make_foe(const Monster& target_mon) {
    Foe foe;
    foe.id = target_mon.id;
    foe.x = target_mon.unit.x;
    foe.y = target_mon.unit.y;
    foe.alive = true;
    foe.size = 2;
    foe.threat = 14;
    foe.monster = &target_mon;
    return foe;
}

void run_charge_case(const GameData& data, Level& level, int cls, int want_mode) {
    if (cls < 0 || std::size_t(cls) >= data.monsters.types.size()) return;
    Monster attacker = make_mon(1, cls, kSelfSubX, kSelfSubY, 0);
    attacker.mode = "RN";
    attacker.charging = 1;
    attacker.chase = 2;
    attacker.steps.clear();
    Monster target_mon = make_mon(2, kClsPlain, kSelfSubX + 1, kSelfSubY, 2);
    Foe foe = make_foe(target_mon);
    std::vector<Foe> foes{ foe };
    d2d::rules::Rng rng{ 1 };
    const Crowd crowd;
    std::vector<Missile> missiles;
    std::ranges::fill(level.walk, std::uint16_t(0));
    (void)monster_update(data, level, attacker, foes, rng, kNowMs, 0.04f, crowd, missiles);
    assert(attacker.mode == (want_mode == kModeA2 ? "A2" : "A1"));
}

void run_melee_case(GameData& data, Level& level, const AiBaseIdCase& row) {
    std::ranges::fill(level.walk, std::uint16_t(0));
    data.monsters.types[kClsPlain].melee_rng = row.melee_rng;
    Monster attacker = make_mon(1, kClsPlain, kSelfSubX, kSelfSubY, 0);
    attacker.next_act = kNowMs;
    attacker.thought_ms = 0;
    attacker.sighted = true;
    attacker.seed = d2d::rules::Rng{ 7 };
    attacker.seed.high = 0;
    const auto [delta_x, delta_y] = offset_for_apart(row.apart, 2, 2);
    if (row.wall_blocked && (delta_x > 0 || delta_y > 0)) {
        const int wall_x = kSelfSubX + delta_x / 2;
        for (int wy = kSelfSubY; wy <= kSelfSubY + delta_y; ++wy) set_wall(level, wall_x, wy, 0x800);
    }
    Monster target_mon = make_mon(2, row.cls, kSelfSubX + delta_x, kSelfSubY + delta_y, 2);
    attacker.set_kind = 2;
    attacker.set_id = target_mon.id;
    Foe foe = make_foe(target_mon);
    std::vector<Foe> foes{ foe };
    d2d::rules::Rng rng{ 1 };
    const Crowd crowd;
    std::vector<Missile> missiles;
    (void)monster_update(data, level, attacker, foes, rng, kNowMs, 0.04f, crowd, missiles);
    assert((attacker.mode == "A1") == (row.want_ret != 0));
}

std::pair<int, int> replay_oracle_cases(GameData& data, Level& level) {
    int replayed = 0;
    int skipped = 0;
    for (const auto& row : kCases) {
        if (row.kind == kKindChargeMode) {
            if (row.cls < 0 || std::size_t(row.cls) >= data.monsters.types.size()) {
                // OOB attacker types are rejected by think() before charge_swing; verified by oracle.
                ++skipped;
                continue;
            }
            run_charge_case(data, level, row.cls, row.want_ret);
            ++replayed;
        } else if (row.kind == kKindInMelee) {
            run_melee_case(data, level, row);
            ++replayed;
        }
    }
    return { replayed, skipped };
}

void run_behavioral_checks() {
    Level level = make_open_level();

    // 1. Remapped mon_bin for viper (0x49), duriel (0xd3), watcher (0x102), and tentacle (0x105).
    {
        d2d::test::TestData fixtures;
        auto& data = fixtures.data;
        init_data(data);
        data.mon_bin[0x49] = 50;
        data.mon_bin[0xD3] = 51;
        data.mon_bin[0x102] = 52;
        data.mon_bin[0x105] = 53;
        data.monsters.types[50].base = 50;
        data.monsters.types[51].base = 51;
        data.monsters.types[52].base = 52;
        data.monsters.types[53].base = 53;
        data.monsters.types[60].base = 50;  // sub-tier viper
        data.monsters.types[61].base = 51;  // sub-tier duriel
        data.monsters.types[62].base = 52;  // sub-tier watcher
        data.monsters.types[63].base = 53;  // sub-tier tentacle

        run_charge_case(data, level, 60, kModeA2);
        run_charge_case(data, level, 61, kModeA2);
        run_charge_case(data, level, kClsViper1, 4);   // raw 0x49 no longer matches
        run_charge_case(data, level, kClsDuriel, 4);   // raw 0xd3 no longer matches

        const AiBaseIdCase sub_watcher{ kKindInMelee, 62, 7, 0, 1, 1, "sub_watcher" };
        const AiBaseIdCase sub_tentacle{ kKindInMelee, 63, 7, 0, 1, 1, "sub_tentacle" };
        const AiBaseIdCase raw_watcher{ kKindInMelee, kClsWatcher1, 7, 0, 1, 0, "raw_watcher" };
        const AiBaseIdCase raw_tentacle{ kKindInMelee, kClsTentacle1, 7, 0, 1, 0, "raw_tentacle" };
        run_melee_case(data, level, sub_watcher);
        run_melee_case(data, level, sub_tentacle);
        run_melee_case(data, level, raw_watcher);
        run_melee_case(data, level, raw_tentacle);
    }

    // 2. Short mon_bin returns -1 (does not fall back to raw IDs).
    {
        d2d::test::TestData fixtures;
        auto& data = fixtures.data;
        init_data(data);
        data.mon_bin.assign(5, 0);
        run_charge_case(data, level, kClsViper1, 4);
        run_charge_case(data, level, kClsDuriel, 4);
        const AiBaseIdCase raw_watcher{ kKindInMelee, kClsWatcher1, 7, 0, 1, 0, "short_watcher" };
        const AiBaseIdCase raw_tentacle{ kKindInMelee, kClsTentacle1, 7, 0, 1, 0, "short_tentacle" };
        run_melee_case(data, level, raw_watcher);
        run_melee_case(data, level, raw_tentacle);
    }

    // 3. Empty mon_bin falls back to raw IDs for BaseId matching.
    {
        d2d::test::TestData fixtures;
        auto& data = fixtures.data;
        init_data(data, true);
        run_charge_case(data, level, kClsViperSub, kModeA2);
        run_charge_case(data, level, kClsDurielSub, kModeA2);
        const AiBaseIdCase sub_watcher{ kKindInMelee, kClsWatcherSub, 7, 0, 1, 1, "empty_watcher" };
        const AiBaseIdCase sub_tentacle{ kKindInMelee, kClsTentacleSub, 7, 0, 1, 1, "empty_tentacle" };
        run_melee_case(data, level, sub_watcher);
        run_melee_case(data, level, sub_tentacle);
    }

    // 4. Nihlathak minion spawn: positive control with valid mon_bin[0x1c5], then short mon_bin skips cleanly.
    {
        d2d::test::TestData fixtures;
        auto& data = fixtures.data;
        init_data(data);
        data.monsters.types[kClsPlain].ai_name = "Nihlathak";
        data.monsters.types[kClsPlain].skill[0] = "MinionSpawner";
        data.monsters.types[kClsPlain].sk_lvl[0] = 1;
        data.skills.rows.resize(10);
        d2d::rules::Skill spawn_sk;
        spawn_sk.id = 1;
        spawn_sk.name = "MinionSpawner";
        spawn_sk.srvdofunc = d2d::rules::ServerDoFunction::kMinionSpawner;
        data.skills.rows[1] = spawn_sk;
        data.skills.by_name[spawn_sk.name] = 1;

        auto run_nihl = [&](std::size_t bin_len, std::size_t mapped_row) {
            data.mon_bin.assign(bin_len, 0);
            if (0x1C5 < bin_len) data.mon_bin[0x1C5] = mapped_row;
            Monster nihl = make_mon(1, kClsPlain, kSelfSubX, kSelfSubY, 0);
            nihl.npc = data.mon_npc[kClsPlain];
            nihl.mode = "SC";
            nihl.skill = 1;
            nihl.skill_frame = 0;
            nihl.unit.mode_ms = kNowMs - 40;
            nihl.mode_until = kNowMs + 200;
            nihl.scheduled_action_ms = kNowMs;
            Monster target_mon = make_mon(2, kClsPlain, kSelfSubX + 2, kSelfSubY, 2);
            Foe foe = make_foe(target_mon);
            std::vector<Foe> foes{ foe };
            d2d::rules::Rng rng{ 1 };
            const Crowd crowd;
            std::vector<Missile> missiles;
            std::vector<Monster> born;
            Spawning::LevelState rooms_in_play;
            rooms_in_play.rooms_up.assign(level.rooms.size(), true);
            rooms_in_play.room_seeds.assign(level.rooms.size(), d2d::rules::Rng{ 1 });
            std::ranges::fill(level.walk, std::uint16_t(0));
            (void)monster_update(data, level, nihl, foes, rng, kNowMs, 0.04f, crowd, missiles, {}, &born, nullptr, nullptr, &rooms_in_play);
            return born.size();
        };

        assert(run_nihl(0x200, kClsPlain) == 1);  // positive control: kMinionSpawner really fires (0x1c5 < 0x200)
        assert(run_nihl(5, 0) == 0);              // short mon_bin skips cleanly without OOB
    }
}

}  // namespace

int main() try {
    d2d::test::TestData fixtures;
    auto& data = fixtures.data;
    init_data(data);
    Level level = make_open_level();

    const auto [replayed, skipped] = replay_oracle_cases(data, level);
    assert(replayed == 17 && skipped == 2 && replayed + skipped == int(std::size(kCases)));
    run_behavioral_checks();
    std::printf("test_ai_charge_melee_baseid: ok (%d replayed, %d skipped, 4 behavioral checks)\n", replayed, skipped);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_ai_charge_melee_baseid: %s\n", error.what());
    return 1;
}
