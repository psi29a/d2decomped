// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d Shadow Master scan (FUN_005eb6d0) and worth-chasing
// (FUN_005eb650) fidelity:
// - mode-only liveness (!gone && mode != "DT" && mode != "DD")
// - attackable flag 0x04 (!buried, !aloft, !riding, !rising, killable)
// - alignment (!friends(2, align) for foes, friends(2, align) for friendly traps)
// - mon_bin trap ID resolution (0x19a..0x1a0 excl. 0x19e) with empty-mon_bin fallback
// - bounds-checked monster.type, fellow.monster.type, mon_is_npc, and pet.target
// Zero-MPQ regression test using d2d::test::TestData.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <outdoor.hpp>
#include <shadows.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct ShadowScanCase {
    int kind;
    int unit_type;
    int cls;
    int mode;
    int gone;
    int flag4;
    int align;
    int dx;
    int special_bits;
    int self_cand;
    int want_traps;
    int want_all;
    int want_close;
    int want_owner_closest;
    int want_worth;
    const char* name;
};

constexpr ShadowScanCase kCases[] = {
#include "../shadow_master_scan_cases.inc"
};

constexpr int kKindWorth = 1;

constexpr int kModeDt = 0;
constexpr int kModeDd = 12;

constexpr int kShadowRow = 1;
constexpr int kPlainRow = 10;
constexpr int kBossRow = 11;
constexpr int kPrimeRow = 12;
constexpr int kNpcBossRow = 13;
constexpr int kNoKillBossRow = 14;
constexpr int kTrapRemappedRow = 20;
constexpr int kTrapBaseBin = 0x19A;
constexpr int kTrapBinLimit = 0x1B0;

constexpr std::uint32_t kNow = 40000;

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }

std::string_view mode_name(int mode) {
    if (mode == kModeDt) return "DT";
    if (mode == kModeDd) return "DD";
    return "NU";
}

bool mode_live_ref(int mode, int gone) { return gone == 0 && mode != kModeDt && mode != kModeDd; }

d2d::test::TestData make_fixture(bool empty_bin = false, std::size_t npc_size = kTrapBinLimit, bool remap_trap = false) {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    data.monsters.types.resize(kTrapBinLimit);
    data.mon_npc.resize(kTrapBinLimit);
    data.mon_is_npc.assign(npc_size, false);
    if (!empty_bin) {
        data.mon_bin.resize(kTrapBinLimit);
        for (std::size_t idx = 0; idx < kTrapBinLimit; ++idx) data.mon_bin[idx] = idx;
        if (remap_trap) {
            data.mon_bin[kTrapBaseBin] = kTrapRemappedRow;
        }
    }
    for (std::size_t row = 0; row < kTrapBinLimit; ++row) {
        auto& info = data.monsters.types[row];
        info.id = "mon";
        info.base = int(row);
        info.size = 1;
        info.threat = 10;
        info.killable = true;
        info.velocity = 4;
        info.can_walk = true;
        info.diff[0].aidel = 15;
        info.diff[0].aip = { 50, 100, 100, 0, 0, 0, 0, 0 };
        info.diff[1].aip = { 50, 100, 100, 0, 0, 0, 0, 0 };
        info.diff[2].aip = { 50, 100, 100, 0, 0, 0, 0, 0 };
        data.mon_npc[row].id = "mon";
        data.mon_npc[row].shape.size = 1;
    }
    data.monsters.types[kShadowRow].ai_name = "ShadowMaster";
    data.monsters.types[kShadowRow].melee_rng = 1;
    data.monsters.types[kBossRow].boss_column = true;
    data.monsters.types[kPrimeRow].prime_evil = true;
    data.monsters.types[kNpcBossRow].boss_column = true;
    if (kNpcBossRow < npc_size) data.mon_is_npc[kNpcBossRow] = true;
    data.monsters.types[kNoKillBossRow].boss_column = true;
    data.monsters.types[kNoKillBossRow].killable = false;
    data.monsters.types[kTrapRemappedRow].base = remap_trap ? kTrapRemappedRow : kTrapBaseBin;
    return fixture;
}

Level make_open_level() {
    Level level;
    level.id = d2d::rules::level_ids::kBloodMoor;
    level.ds1 = d2d::ds1::Map(20, 20, 1, 1);
    level.walk.assign(std::size_t(20 * 5 * 20 * 5), std::uint16_t(0));
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 20, .height = 20 });
    return level;
}

void run_oracle_case(const ShadowScanCase& row, const d2d::test::TestData& fixture) {
    const auto& data = fixture.data;
    const bool valid_cls = row.cls >= 0 && std::size_t(row.cls) < data.monsters.types.size();
    const bool is_monster = row.unit_type == 1;
    const bool live = mode_live_ref(row.mode, row.gone);
    const bool npc = valid_cls && std::size_t(row.cls) < data.mon_is_npc.size() && data.mon_is_npc[std::size_t(row.cls)];
    const bool killable = valid_cls && data.monsters.types[std::size_t(row.cls)].killable;
    const bool boss = valid_cls && data.monsters.types[std::size_t(row.cls)].boss_column;
    const bool prime = valid_cls && data.monsters.types[std::size_t(row.cls)].prime_evil;
    const bool special = (row.special_bits & 0x0E) != 0;

    if (row.kind == kKindWorth) {
        const bool got = !row.self_cand && valid_cls && d2d::rules::shadow_worth(is_monster, !live, npc, killable, boss, prime, special);
        assert(int(got) == row.want_worth);
        return;
    }

    std::vector<d2d::rules::ShadowUnit> units;
    units.push_back({ .type = 1, .x = 10, .y = 10, .foe = false });
    units.push_back({ .type = 0, .x = 10, .y = 10, .targetable = false, .foe = false });
    const int pet_idx = 0;
    const int owner_idx = 1;

    if (!row.self_cand) {
        int mon_id = -1;
        if (valid_cls) {
            const int base = data.monsters.types[std::size_t(row.cls)].base;
            mon_id = base >= 0 ? base : row.cls;
        }
        const bool side = d2d::rules::friends(2, row.align);
        units.push_back({
            .type = row.unit_type,
            .x = 10 + row.dx,
            .y = 10,
            .targetable = live && row.flag4 != 0,
            .dying = !live,
            .foe = !side,
            .worth = valid_cls && d2d::rules::shadow_worth(is_monster, !live, npc, killable, boss, prime, special),
            .side = side,
            .monster_id = mon_id,
        });
    }

    const auto scan = d2d::rules::shadow_scan(units, pet_idx, owner_idx);
    assert(scan.traps == row.want_traps);
    assert(scan.all == row.want_all);
    assert(scan.close_count == row.want_close);
    assert(int(scan.owner_closest >= 0) == row.want_owner_closest);
    assert(int(scan.worth >= 0) == row.want_worth);
}

Fight::Pet make_shadow_pet(const GameData& data, const Level& level, int x, int y) {
    Fight::Pet pet;
    pet.mirror = true;
    pet.where = &level;
    pet.monster.id = 1;
    pet.monster.type = kShadowRow;
    pet.monster.npc = data.mon_npc[kShadowRow];
    pet.monster.mode = "NU";
    pet.monster.align = 2;
    pet.monster.stats.hit_points = 100;
    pet.monster.hit_points = 100;
    pet.monster.unit.x = subtile_center(x);
    pet.monster.unit.y = subtile_center(y);
    pet.monster.unit.shape.size = 1;
    pet.monster.next_act = kNow;
    pet.skill_list.push_back({ .id = 0, .level = 1, .kind = 1, .mode = 4 });
    return pet;
}

Monster make_mon(const GameData& data, int cls, int mode, int gone, int align, int x, int y, int id) {
    Monster mon;
    mon.id = id;
    mon.type = cls;
    if (cls >= 0 && std::size_t(cls) < data.monsters.types.size()) mon.npc = data.mon_npc[std::size_t(cls)];
    mon.mode = mode_name(mode);
    mon.stats.hit_points = 100;
    mon.hit_points = (mode == kModeDt || mode == kModeDd) ? 100 : 0;
    mon.gone = gone != 0;
    mon.align = align;
    mon.unit.x = subtile_center(x);
    mon.unit.y = subtile_center(y);
    mon.unit.shape.size = 1;
    return mon;
}

void run_pets_turn_checks() {
    const Crowd crowd;
    const Level level = make_open_level();

    // 1. Live (NU, hp == 0) neutral (align == 1) monster is targeted; DT/DD/gone, OOB, and unattackable are ignored.
    {
        d2d::test::TestData fixture = make_fixture(false, 4, false);  // short mon_is_npc
        World world(&fixture.data, -1, -1);
        world.level = &level;
        world.fight.enter(&level);
        world.actor->player.x = subtile_center(5);
        world.actor->player.y = subtile_center(10);
        auto& fight = world.fight;
        fight.monsters.push_back(make_mon(fixture.data, kPlainRow, kModeDt, 0, 0, 14, 10, 10));
        fight.monsters.push_back(make_mon(fixture.data, kPlainRow, kModeDd, 0, 0, 14, 10, 11));
        fight.monsters.push_back(make_mon(fixture.data, kPlainRow, 1, 1, 0, 14, 10, 12));
        fight.monsters.push_back(make_mon(fixture.data, -1, 1, 0, 0, 14, 10, 13));
        fight.monsters.push_back(make_mon(fixture.data, kTrapBinLimit + 5, 1, 0, 0, 14, 10, 14));
        Monster buried = make_mon(fixture.data, kPlainRow, 1, 0, 0, 14, 10, 15);
        buried.buried = true;
        fight.monsters.push_back(std::move(buried));
        fight.monsters.push_back(make_mon(fixture.data, kPlainRow, 1, 0, 2, 14, 10, 16));   // friendly
        fight.monsters.push_back(make_mon(fixture.data, kBossRow, 1, 0, 1, 18, 10, 17));    // neutral (Confused) NU hp=0 boss

        Fight::Pet shadow = make_shadow_pet(fixture.data, level, 10, 10);
        shadow.target = 999;  // OOB pet.target must not crash
        world.actor->pets.push_back(std::move(shadow));
        fight.pets_turn(kNow, 0.04f, crowd);
        assert(world.actor->pets[0].target == 7);
    }

    // 2. Remapped mon_bin, empty mon_bin, OOB fellow trap type, and dead fellow traps run cleanly through master_think.
    for (int variant = 0; variant < 2; ++variant) {
        const bool empty_bin = variant == 1;
        d2d::test::TestData fixture = make_fixture(empty_bin, kTrapBinLimit, !empty_bin);
        World world(&fixture.data, -1, -1);
        world.level = &level;
        world.fight.enter(&level);
        world.actor->player.x = subtile_center(5);
        world.actor->player.y = subtile_center(10);
        auto& fight = world.fight;
        fight.monsters.push_back(make_mon(fixture.data, kBossRow, 1, 0, 0, 18, 10, 30));

        Fight::Pet shadow = make_shadow_pet(fixture.data, level, 10, 10);
        Fight::Pet trap_live = make_shadow_pet(fixture.data, level, 12, 10);
        trap_live.mirror = false;
        trap_live.monster.type = empty_bin ? kTrapBaseBin : kTrapRemappedRow;
        Fight::Pet trap_dead = make_shadow_pet(fixture.data, level, 12, 11);
        trap_dead.mirror = false;
        trap_dead.monster.type = kTrapBaseBin;
        trap_dead.monster.mode = "DT";
        Fight::Pet trap_oob = make_shadow_pet(fixture.data, level, 12, 12);
        trap_oob.mirror = false;
        trap_oob.monster.type = -1;

        world.actor->pets.push_back(std::move(shadow));
        world.actor->pets.push_back(std::move(trap_live));
        world.actor->pets.push_back(std::move(trap_dead));
        world.actor->pets.push_back(std::move(trap_oob));
        fight.pets_turn(kNow, 0.04f, crowd);
        assert(world.actor->pets[0].target == 0);
    }
}

}  // namespace

int main() try {
    const d2d::test::TestData fixture = make_fixture();
    int ran = 0;
    for (const auto& row : kCases) {
        run_oracle_case(row, fixture);
        ++ran;
    }
    run_pets_turn_checks();
    std::printf("test_shadow_master_scan: ok (%d oracle cases + extra checks)\n", ran);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_shadow_master_scan: %s\n", error.what());
    return 1;
}
