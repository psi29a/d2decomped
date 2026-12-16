// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock game.exe 1.14d Act 1 FallenShaman corpse searches:
// - Unique FallenShaman (FUN_005f1380): BaseId 0x13/0x3a via mon_bin and
//   FUN_00463860, align == 0 (FUN_006259b0), non-self, !gone, DD mode, !udead,
//   !shatter, not champion/unique, squared Euclidean distance <= aip4 * aip4.
// - Non-unique FallenShaman (FUN_005dcda0): linear near_distance <= aip4 * aip4,
//   non-self, !gone, DD mode, !udead, !shatter, leader == self (no align/BaseId check).
// Zero-MPQ regression test using d2d::test::TestData.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <uniques.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct Act1SearchCase {
    int kind;
    int cand_base_kind;
    int cand_align;
    int cand_mode;
    int cand_udead;
    int cand_shatter;
    int cand_boss;
    int cand_same_leader;
    int cand_is_self;
    int dx;
    int dy;
    int searcher_size;
    int aip4;
    int cur_fine;
    int want_found;
    const char* name;
};

constexpr Act1SearchCase kCases[] = {
#include "../act1_search_cases.inc"
};

constexpr int kResurrectSkill = 228;
constexpr int kFallenBase = 0x13;
constexpr int kShamanRow = 0x3a;
constexpr int kOtherRow = 0x05;
constexpr int kVariantRow = 0x41;
constexpr int kOobRow = 0x120;
constexpr int kRowLimit = 0x100;
constexpr int kOriginSub = 300;
constexpr int kMapTiles = 160;

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }

std::string_view mode_name(int mode_id) {
    if (mode_id == 0) return "DT";
    if (mode_id == 12) return "DD";
    return "NU";
}

d2d::rules::Boss boss_kind(int flags) {
    if (flags == 4) return d2d::rules::Boss::champion;
    if (flags == 8) return d2d::rules::Boss::unique;
    if (flags == 16) return d2d::rules::Boss::minion;
    return d2d::rules::Boss::none;
}

void init_shaman_fixture(d2d::test::TestData& fixture, int shaman_row, int fallen_row, int searcher_size, int aip4, bool fill_mon_bin) {
    auto& data = fixture.data;
    if (fill_mon_bin) {
        data.mon_bin.resize(kRowLimit);
        for (int idx = 0; idx < kRowLimit; ++idx) data.mon_bin[std::size_t(idx)] = std::size_t(idx);
    }
    data.monsters.types.resize(kRowLimit);
    data.mon_npc.resize(kRowLimit);
    fixture.mon_level(1, 100, 10, 10, 10);

    auto& resurrect = fixture.skill(kResurrectSkill, "Resurrect");
    resurrect.srvdofunc = d2d::rules::ServerDoFunction(97);
    data.mon_seqs["S1"] = { { "S1", 0, 1 } };

    auto& shaman_type = fixture.monster(shaman_row, "fallenshaman1");
    shaman_type.ai_name = "FallenShaman";
    shaman_type.size = searcher_size;
    shaman_type.can_walk = true;
    shaman_type.velocity = 4;
    shaman_type.skill[0] = "Resurrect";
    shaman_type.sk_mode[0] = "S1";
    shaman_type.diff[0].aidist = 40;
    shaman_type.diff[0].aip = { 100, 0, 0, aip4, 0, 0, 0, 0 };

    auto& fallen_type = fixture.monster(fallen_row, "fallen1");
    fallen_type.ai_name = "Fallen";
    fallen_type.size = 2;
    fallen_type.can_walk = true;

    auto& variant_type = fixture.monster(kVariantRow, "fallen2", fallen_row);
    variant_type.ai_name = "Fallen";
    variant_type.size = 2;
    variant_type.can_walk = true;

    auto& other_type = fixture.monster(kOtherRow, "zombie1");
    other_type.ai_name = "Zombie";
    other_type.size = 2;
    other_type.can_walk = true;
}

}   // namespace

int main() try {
    Level level;
    level.id = d2d::rules::level_ids::kBloodMoor;
    level.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
    level.walk.assign(std::size_t(kMapTiles * 5 * kMapTiles * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });

    std::array<Foe, 1> foes{};
    foes[0].x = subtile_center(kOriginSub);
    foes[0].y = subtile_center(kOriginSub - 10);
    foes[0].size = 2;
    foes[0].alive = true;
    foes[0].threat = 14;

    const Crowd crowd;
    std::ptrdiff_t checked = 0;

    for (const auto& row : kCases) {
        d2d::test::TestData fixture;
        init_shaman_fixture(fixture, kShamanRow, kFallenBase, row.searcher_size, row.aip4, true);
        auto& data = fixture.data;

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        std::vector<Missile> shots;
        std::vector<Monster> pack;

        const int cand_row = row.cand_base_kind == 1 ? kShamanRow
                           : row.cand_base_kind == 2 ? kOtherRow
                           : row.cand_base_kind == 4 ? kVariantRow
                                                     : kFallenBase;

        if (row.cand_is_self != 0) {
            Monster self = make_monster(data, cand_row, subtile_center(kOriginSub), subtile_center(kOriginSub), spawn, 0);
            self.id = 1;
            self.aware = true;
            self.first_sight = true;
            self.type = row.cand_base_kind == 3 ? kOobRow : cand_row;
            self.boss = row.kind == 0 ? d2d::rules::Boss::unique : boss_kind(row.cand_boss);
            self.mode = mode_name(row.cand_mode);
            self.set_life_fine(row.cur_fine);
            self.corpse_used = row.cand_udead != 0;
            self.shatter = row.cand_shatter != 0;
            self.align = row.cand_align;
            self.leader = row.cand_same_leader ? 0 : -1;
            pack.push_back(std::move(self));
        } else {
            Monster self = make_monster(data, kShamanRow, subtile_center(kOriginSub), subtile_center(kOriginSub), spawn, 0);
            self.id = 1;
            self.aware = true;
            self.first_sight = true;
            self.boss = row.kind == 0 ? d2d::rules::Boss::unique : d2d::rules::Boss::none;

            Monster cand = make_monster(data, cand_row, subtile_center(kOriginSub + row.dx), subtile_center(kOriginSub + row.dy), spawn, 0);
            cand.id = 2;
            cand.type = row.cand_base_kind == 3 ? kOobRow : cand_row;
            cand.align = row.cand_align;
            cand.mode = mode_name(row.cand_mode);
            cand.set_life_fine(row.cur_fine);
            cand.corpse_used = row.cand_udead != 0;
            cand.shatter = row.cand_shatter != 0;
            cand.boss = boss_kind(row.cand_boss);
            cand.leader = row.cand_same_leader ? 0 : -1;

            pack.push_back(std::move(self));
            pack.push_back(std::move(cand));
        }

        monster_update(data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        const bool raised = pack[0].mode == "S1" && pack[0].skill == kResurrectSkill && pack[0].skill_unit == 1;
        assert(raised == (row.want_found != 0));
        ++checked;
    }
    assert(checked == std::ssize(kCases));

    // Additional regressions: gone, mode-only DD vs DT/NU, OOB types, shifted/short/empty mon_bin, tie-breaking.
    auto run_pair = [&](bool unique_self, int cand_type_id, int cand_align, std::string_view cand_mode, int cur_fine,
                        bool gone, int leader, auto&& setup_data) {
        d2d::test::TestData fixture;
        init_shaman_fixture(fixture, kShamanRow, kFallenBase, 2, 15, true);
        auto& data = fixture.data;
        setup_data(data);

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        std::vector<Missile> shots;

        const int shaman_row = int(data.mon_bin.size() > kShamanRow ? data.mon_bin[kShamanRow] : kShamanRow);
        Monster self = make_monster(data, shaman_row, subtile_center(kOriginSub), subtile_center(kOriginSub), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;
        self.boss = unique_self ? d2d::rules::Boss::unique : d2d::rules::Boss::none;

        const int make_row = (cand_type_id >= 0 && std::size_t(cand_type_id) < data.monsters.types.size()) ? cand_type_id : kFallenBase;
        Monster cand = make_monster(data, make_row, subtile_center(kOriginSub + 10), subtile_center(kOriginSub), spawn, 0);
        cand.id = 2;
        cand.type = cand_type_id;
        cand.align = cand_align;
        cand.mode = cand_mode;
        cand.set_life_fine(cur_fine);
        cand.gone = gone;
        cand.leader = leader;

        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        pack.push_back(std::move(cand));
        monster_update(data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        return pack[0].skill == kResurrectSkill && pack[0].skill_unit == 1;
    };

    const bool unique_gone_skipped = run_pair(true, kFallenBase, 0, "DD", 0, true, 0, [](GameData&) {});
    const bool group_gone_skipped = run_pair(false, kFallenBase, 0, "DD", 0, true, 0, [](GameData&) {});
    assert(!unique_gone_skipped && !group_gone_skipped);

    const bool unique_dd_pos_hp = run_pair(true, kFallenBase, 0, "DD", 25600, false, -1, [](GameData&) {});
    const bool group_dd_pos_hp = run_pair(false, kFallenBase, 1, "DD", 25600, false, 0, [](GameData&) {});
    const bool unique_dt_zero_hp = run_pair(true, kFallenBase, 0, "DT", 0, false, -1, [](GameData&) {});
    const bool group_nu_zero_hp = run_pair(false, kFallenBase, 0, "NU", 0, false, 0, [](GameData&) {});
    assert(unique_dd_pos_hp && group_dd_pos_hp && !unique_dt_zero_hp && !group_nu_zero_hp);

    // OOB other.type is safely skipped by unique, and safely accepted by non-unique when leader == self.
    const bool unique_neg_type = run_pair(true, -1, 0, "DD", 0, false, 0, [](GameData&) {});
    const bool unique_oob_type = run_pair(true, kOobRow, 0, "DD", 0, false, 0, [](GameData&) {});
    const bool group_neg_type = run_pair(false, -1, 2, "DD", 0, false, 0, [](GameData&) {});
    const bool group_oob_type = run_pair(false, kOobRow, 1, "DD", 0, false, 0, [](GameData&) {});
    assert(!unique_neg_type && !unique_oob_type && group_neg_type && group_oob_type);

    // Shifted mon_bin: 0x13 -> 70, 0x3a -> 71 while rows 0x13 and 0x3a keep unmapped base ids.
    auto setup_shifted = [](GameData& data) {
        data.mon_bin[kFallenBase] = 70;
        data.mon_bin[kShamanRow] = 71;
        data.monsters.types[70] = data.monsters.types[kFallenBase];
        data.monsters.types[70].base = 70;
        data.monsters.types[71] = data.monsters.types[kShamanRow];
        data.monsters.types[71].base = 71;
    };
    const bool shifted_accepts_70 = run_pair(true, 70, 0, "DD", 0, false, -1, setup_shifted);
    const bool shifted_accepts_71 = run_pair(true, 71, 0, "DD", 0, false, -1, setup_shifted);
    const bool shifted_rejects_old_13 = run_pair(true, kFallenBase, 0, "DD", 0, false, -1, setup_shifted);
    const bool shifted_rejects_old_3a = run_pair(true, kShamanRow, 0, "DD", 0, false, -1, setup_shifted);
    assert(shifted_accepts_70 && shifted_accepts_71 && !shifted_rejects_old_13 && !shifted_rejects_old_3a);

    // Short mon_bin returns -1; raw_base == -1 must NOT match -1 == -1.
    auto setup_short = [](GameData& data) {
        data.mon_bin.resize(0x10);
        data.monsters.types[kOtherRow].base = -1;
    };
    const bool short_rejects_fallen = run_pair(true, kFallenBase, 0, "DD", 0, false, -1, setup_short);
    const bool short_rejects_neg_base = run_pair(true, kOtherRow, 0, "DD", 0, false, -1, setup_short);
    assert(!short_rejects_fallen && !short_rejects_neg_base);

    // Empty mon_bin falls back to 0x13 and 0x3a directly.
    const bool empty_bin_accepts_fallen = run_pair(true, kFallenBase, 0, "DD", 0, false, -1, [](GameData& data) { data.mon_bin.clear(); });
    const bool empty_bin_accepts_shaman = run_pair(true, kShamanRow, 0, "DD", 0, false, -1, [](GameData& data) { data.mon_bin.clear(); });
    assert(empty_bin_accepts_fallen && empty_bin_accepts_shaman);

    // Tie-breaking: unique selects order.back() (oldest room_stamp in near_order); group selects first in pack.
    auto pick_among_two = [&](bool unique_self, std::uint32_t stamp1, std::uint32_t stamp2) {
        d2d::test::TestData fixture;
        init_shaman_fixture(fixture, kShamanRow, kFallenBase, 2, 15, true);
        auto& data = fixture.data;

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        std::vector<Missile> shots;

        Monster self = make_monster(data, kShamanRow, subtile_center(kOriginSub), subtile_center(kOriginSub), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;
        self.boss = unique_self ? d2d::rules::Boss::unique : d2d::rules::Boss::none;
        self.unit.room_stamp = 30;

        Monster first = make_monster(data, kFallenBase, subtile_center(kOriginSub + 12), subtile_center(kOriginSub), spawn, 0);
        first.id = 2;
        first.mode = "DD";
        first.hit_points = 0;
        first.leader = 0;
        first.unit.room_stamp = stamp1;

        Monster second = make_monster(data, kFallenBase, subtile_center(kOriginSub + 5), subtile_center(kOriginSub), spawn, 0);
        second.id = 3;
        second.mode = "DD";
        second.hit_points = 0;
        second.leader = 0;
        second.unit.room_stamp = stamp2;

        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        pack.push_back(std::move(first));
        pack.push_back(std::move(second));
        monster_update(data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        assert(pack[0].skill == kResurrectSkill);
        return pack[0].skill_unit;
    };

    const int unique_pick_a = pick_among_two(true, 10, 20);
    const int unique_pick_b = pick_among_two(true, 20, 10);
    const int group_pick_first = pick_among_two(false, 20, 10);
    assert(unique_pick_a == 1 && unique_pick_b == 2 && group_pick_first == 1);

    std::printf("test_act1_search: ok (%td cases)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_act1_search: %s\n", error.what());
    return 1;
}
