// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Teleportation MonUMod 26 (FUN_005b11f0 -> teleport_mod) against Game.exe 1.14d:
// - Maps BaseIds 0xa (bighead1), 0x159 (councilmember1), and 0x22d
//   (baalhighpriest) through game_data.mon_bin so Expansion-shifted rows match.
// - Checks whole-HP < 30% (stats.hit_points <= 0 -> 0%), random seed draw order
//   (40%, 15%, 25%), non-town rejection, and stat 0xc << 8 fine heal clamp.
// Zero-MPQ regression test using d2d::test::TestData and tools/emu/teleport_mod.py cases.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <montypes.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <spawning.hpp>
#include <test_data.hpp>
#include <uniques.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

struct TeleportModCase {
    int alive;
    int has_mod26;
    int unit_cls;
    int dist;
    int cur_hp_pts;
    int max_hp_pts;
    int spot_ok;
    int room_ok;
    int is_town;
    int no_heal;
    int level;
    std::uint32_t seed_low;
    std::uint32_t seed_high;
    int want_teleported;
    int want_hp_fine;
    std::uint32_t want_seed_low;
    std::uint32_t want_seed_high;
};

constexpr TeleportModCase kOracleCases[] = {
#include "../teleport_mod_cases.inc"
};

constexpr int kRowLimit = 580;
constexpr int kSkillMonTeleport = 0xB8;
constexpr int kMapTiles = 16;
constexpr int kMapSubtiles = kMapTiles * 5;
constexpr int kCasterX = 20;
constexpr int kCasterY = 20;

float sub_centre(int sub) { return (float(sub) + 0.5f) / 5.f; }
int d2d_row(int raw_cls) { return raw_cls >= 410 ? raw_cls + 1 : raw_cls; }

void build_fixture(d2d::test::TestData& fixture, const TeleportModCase& row) {
    auto& data = fixture.data;
    data.mon_bin.assign(0x230, 0);
    for (int idx = 0; idx < 0x230; ++idx) data.mon_bin[std::size_t(idx)] = std::size_t(d2d_row(idx));
    data.monsters.types.resize(kRowLimit);
    data.mon_npc.resize(kRowLimit);
    fixture.mon_level(1, 100, 10, 10, 10);

    auto& teleport_skill = fixture.skill(kSkillMonTeleport, "MonTeleport");
    teleport_skill.srvdofunc = d2d::rules::ServerDoFunction::kMonTeleport;

    auto define_type = [&](int raw_cls, const std::string& id, int raw_base, bool is_melee) {
        const int row_id = d2d_row(raw_cls);
        auto& type = fixture.monster(row_id, id, d2d_row(raw_base));
        type.ai_name = "DummyIdle";
        type.size = 2;
        type.killable = true;
        type.can_walk = false;
        type.melee = is_melee;
        type.diff[0].aidist = 80;
        type.diff[0].aidel = 15;
        data.mon_npc[std::size_t(row_id)].shape = UnitShape::monster(2, false, false, false);
    };

    define_type(0x0A, "bighead1", 0x0A, false);
    define_type(0x159, "councilmember1", 0x159, false);
    define_type(0x22D, "baalhighpriest", 0x22D, false);
    define_type(560, "baalhighpriest_var", 0x22D, false);
    define_type(0x120, "ranged_base", 0x120, false);
    define_type(561, "ranged_nonmelee", 0x120, false);
    define_type(562, "flag_melee", 0x120, true);
    data.monsters.types[std::size_t(d2d_row(row.unit_cls))].level[0] = row.level;
}

Level make_level(const TeleportModCase& row) {
    Level level;
    level.id = row.is_town ? d2d::rules::level_ids::kHarrogath : d2d::rules::level_ids::kBloodyFoothills;
    level.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
    level.walk.assign(std::size_t(kMapSubtiles) * std::size_t(kMapSubtiles), row.spot_ok ? 0 : 0x0400);
    if (row.room_ok)
        level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });
    return level;
}

void run_oracle_case(const TeleportModCase& row) {
    d2d::test::TestData fixture;
    build_fixture(fixture, row);
    const auto& data = fixture.data;
    const Level level = make_level(row);
    const Crowd crowd;
    std::vector<Missile> shots;
    d2d::rules::Rng loop_rng(7);
    d2d::rules::Rng spawn(0x5eed);

    Spawning::LevelState rooms;
    rooms.rooms_up.assign(level.rooms.size(), true);
    rooms.room_seeds.assign(level.rooms.size(), d2d::rules::Rng(1));

    std::vector<Monster> pack;
    pack.push_back(make_monster(data, d2d_row(row.unit_cls), sub_centre(kCasterX), sub_centre(kCasterY), spawn, 0));
    pack[0].id = 1;
    pack[0].boss = d2d::rules::Boss::unique;
    pack[0].first_sight = true;
    pack[0].mods = { row.has_mod26 ? d2d::rules::umod::teleport : d2d::rules::umod::stoneskin };
    pack[0].stats.level = row.level;
    pack[0].stats.hit_points = row.max_hp_pts;
    pack[0].hit_points = row.cur_hp_pts;
    pack[0].life_frac = 0;
    pack[0].max_life_frac = 0;
    pack[0].seed.low = row.seed_low;
    pack[0].seed.high = row.seed_high;
    if (!row.alive) {
        pack[0].gone = true;
        pack[0].mode = "DD";
    }
    if (row.no_heal) pack[0].no_heal_until = 50000;

    std::array<Foe, 1> foes{};
    foes[0].x = sub_centre(kCasterX + row.dist);
    foes[0].y = sub_centre(kCasterY);
    foes[0].size = 2;
    foes[0].alive = true;

    if (row.is_town) {
        foes[0].id = 42;
        pack[0].set_kind = 1;
        pack[0].set_id = 42;
    }

    monster_update(data, level, pack[0], foes, loop_rng, 40000, 0.04f, crowd, shots, pack, nullptr, nullptr, nullptr, &rooms);

    const bool did_tp = pack[0].skill == kSkillMonTeleport && pack[0].at_point;
    assert(did_tp == (row.want_teleported != 0));
    assert(pack[0].seed.low == row.want_seed_low);
    assert(pack[0].seed.high == row.want_seed_high);
    assert(pack[0].life_fine() == row.want_hp_fine);
    if (did_tp) {
        assert(pack[0].skill_x >= 1 && pack[0].skill_x < kMapSubtiles);
        assert(pack[0].skill_y >= 1 && pack[0].skill_y < kMapSubtiles);
    }
}

void test_fine_heal_clamp_and_zero_max_hp() {
    TeleportModCase base = kOracleCases[10];   // var BaalHighPriest at 29/100 HP with heal seed
    d2d::test::TestData fixture;
    build_fixture(fixture, base);
    const auto& data = fixture.data;
    const Level level = make_level(base);
    const Crowd crowd;
    std::vector<Missile> shots;
    d2d::rules::Rng loop_rng(7);
    d2d::rules::Rng spawn(0x5eed);
    Spawning::LevelState rooms;
    rooms.rooms_up.assign(1, true);
    rooms.room_seeds.assign(1, d2d::rules::Rng(1));
    std::array<Foe, 1> foes{};
    foes[0].x = sub_centre(kCasterX + 25);
    foes[0].y = sub_centre(kCasterY);
    foes[0].size = 2;
    foes[0].alive = true;

    // 1. Fractional life_fine() + (level << 8) clamps at max_life_fine() without overhealing.
    {
        std::vector<Monster> pack{
            make_monster(data, d2d_row(560), sub_centre(kCasterX), sub_centre(kCasterY), spawn, 0),
        };
        pack[0].id = 1;
        pack[0].boss = d2d::rules::Boss::unique;
        pack[0].first_sight = true;
        pack[0].mods = { d2d::rules::umod::teleport };
        pack[0].stats.level = 80;
        pack[0].stats.hit_points = 100;
        pack[0].max_life_frac = 200;   // max_life_fine = 100 * 256 - 200 = 25400
        pack[0].hit_points = 20;
        pack[0].life_frac = 0;         // life_fine = 20 * 256 = 5120
        pack[0].seed.low = base.seed_low;
        pack[0].seed.high = base.seed_high;
        monster_update(data, level, pack[0], foes, loop_rng, 40000, 0.04f, crowd, shots, pack, nullptr, nullptr, nullptr, &rooms);
        assert(pack[0].skill == kSkillMonTeleport);
        assert(pack[0].life_fine() == pack[0].max_life_fine());
    }

    // 2. stats.hit_points == 0 with living unit (e.g. lifeless / custom stats) evaluates < 30% -> low.
    {
        std::vector<Monster> pack{
            make_monster(data, d2d_row(560), sub_centre(kCasterX), sub_centre(kCasterY), spawn, 0),
        };
        pack[0].id = 1;
        pack[0].boss = d2d::rules::Boss::unique;
        pack[0].first_sight = true;
        pack[0].mods = { d2d::rules::umod::teleport };
        pack[0].stats.level = 10;
        pack[0].stats.hit_points = 0;
        pack[0].hit_points = 1;
        pack[0].seed.low = base.seed_low;
        pack[0].seed.high = base.seed_high;
        monster_update(data, level, pack[0], foes, loop_rng, 40000, 0.04f, crowd, shots, pack, nullptr, nullptr, nullptr, &rooms);
        assert(pack[0].skill == kSkillMonTeleport);
    }

    // 3. Fractional HP floors cleanly via (life_fine >> 8) matching FUN_00621f20 (sar 8).
    {
        auto make_baal = [&](int frac) {
            auto unit = make_monster(data, d2d_row(560), sub_centre(kCasterX), sub_centre(kCasterY), spawn, 0);
            unit.id = 1;
            unit.boss = d2d::rules::Boss::unique;
            unit.first_sight = true;
            unit.mods = { d2d::rules::umod::teleport };
            unit.stats.level = 10;
            unit.stats.hit_points = 100;
            unit.max_life_frac = 0;
            unit.hit_points = 30;
            unit.life_frac = frac;
            unit.seed.low = base.seed_low;
            unit.seed.high = base.seed_high;
            return unit;
        };
        std::vector<Monster> low_pack{ make_baal(128) };   // life_fine = 7552 -> 29 whole HP (< 30%)
        monster_update(data, level, low_pack[0], foes, loop_rng, 40000, 0.04f, crowd, shots, low_pack, nullptr, nullptr, nullptr, &rooms);
        assert(low_pack[0].skill == kSkillMonTeleport);

        std::vector<Monster> high_pack{ make_baal(0) };    // life_fine = 7680 -> 30 whole HP (>= 30%)
        monster_update(data, level, high_pack[0], foes, loop_rng, 40000, 0.04f, crowd, shots, high_pack, nullptr, nullptr, nullptr, &rooms);
        assert(high_pack[0].skill != kSkillMonTeleport);
    }
}

}   // namespace

int main() try {
    std::ptrdiff_t checked = 0;
    for (const auto& row : kOracleCases) {
        run_oracle_case(row);
        ++checked;
    }
    test_fine_heal_clamp_and_zero_max_hp();
    std::printf("test_teleport_mod: %td oracle cases + fine-heal/zero-max-hp checks passed\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_teleport_mod: %s\n", error.what());
    return 1;
}
