// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d FUN_005e26d0 (Act5Ai::minion_search for Overseer & Nihlathak):
// - Bounds-checked mon_bin[0x1c5] lookup and candidate MonType bounds check.
// - Skips DT / DD modes even when hit_points > 0 (FUN_0063ea40).
// - Uses life_fine() >> 8 / max_life_fine() >> 8 with max_hp <= 0 -> 0 (FUN_00621f20).
// - Wires Overseer's ThinkUnit::kin aim (aim_kin) so Bestow heals hurt minions.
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
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct MinionSearchCase {
    int kind;
    int hurt_reach;
    int free_reach;
    int cand_cls_kind;
    int cand_mode;
    int searcher_align;
    int cand_align;
    int bloodlust;
    int cand_boss_kind;
    int dx;
    int dy;
    int cur_hp_pts;
    int cur_hp_frac;
    int max_hp_pts;
    int max_hp_frac;
    int want_count;
    int want_hurt;
    int want_free;
    const char* name;
};

constexpr MinionSearchCase kCases[] = {
#include "../minion_search_cases.inc"
};

constexpr int kBestowSkill = 287;
constexpr int kWhipSkill = 288;
constexpr int kSearcherRow = 0x1c4;
constexpr int kMinionBase = 0x1c5;
constexpr int kMinionVarRow = 0x1f9;
constexpr int kOtherRow = 0x1fa;
constexpr int kRowLimit = 0x200;
constexpr int kMapTiles = 50;
constexpr int kOriginX = 100;
constexpr int kOriginY = 100;
constexpr std::uint32_t kNow = 40000;

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }

Level make_open_level(int id) {
    Level level;
    level.id = id;
    level.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
    level.walk.assign(std::size_t(kMapTiles * 5 * kMapTiles * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });
    return level;
}

d2d::test::TestData make_fixture(int minion_base) {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    data.mon_bin.resize(kRowLimit);
    for (int idx = 0; idx < kRowLimit; ++idx) data.mon_bin[std::size_t(idx)] = std::size_t(idx);
    if (0x1c5 < data.mon_bin.size() && minion_base >= 0) data.mon_bin[0x1c5] = std::size_t(minion_base);
    data.monsters.types.resize(kRowLimit);
    data.mon_npc.resize(kRowLimit);
    fixture.mon_level(1, 100, 10, 10, 10);

    auto& bestow = fixture.skill(kBestowSkill, "Bestow");
    bestow.srvdofunc = d2d::rules::ServerDoFunction::kBestow;
    bestow.calc[0].code = { { d2d::rules::Calc::Const, 20 } };
    bestow.calc[1].code = { { d2d::rules::Calc::Const, 20 } };

    auto& whip = fixture.skill(kWhipSkill, "OverseerWhip");
    whip.srvdofunc = d2d::rules::ServerDoFunction::kOverseerWhip;
    whip.auratarget = "bloodlust";
    whip.auralen.code = { { d2d::rules::Calc::Const, 100 } };
    whip.calc[0].code = { { d2d::rules::Calc::Const, 100 } };

    fixture.state("bloodlust", true);

    auto& minion_base_type = fixture.monster(kMinionBase, "minion1", minion_base >= 0 ? minion_base : kMinionBase);
    minion_base_type.size = 1;
    minion_base_type.can_walk = true;
    minion_base_type.velocity = 4;
    data.mon_npc[kMinionBase].shape = UnitShape::monster(1, false, false, false);

    auto& minion_var_type = fixture.monster(kMinionVarRow, "minion2", minion_base >= 0 ? minion_base : kMinionBase);
    minion_var_type.size = 1;
    minion_var_type.can_walk = true;
    minion_var_type.velocity = 4;
    data.mon_npc[kMinionVarRow].shape = UnitShape::monster(1, false, false, false);

    auto& other_type = fixture.monster(kOtherRow, "other_mon", 0x10);
    other_type.size = 1;
    other_type.can_walk = true;
    other_type.velocity = 4;
    data.mon_npc[kOtherRow].shape = UnitShape::monster(1, false, false, false);

    return fixture;
}

d2d::rules::Boss boss_from_kind(int kind) {
    switch (kind) {
        case 1: return d2d::rules::Boss::minion;
        case 2: return d2d::rules::Boss::champion;
        case 3: return d2d::rules::Boss::unique;
        case 4: return d2d::rules::Boss::superunique;
        default: return d2d::rules::Boss::none;
    }
}

Monster make_candidate(const GameData& data, const MinionSearchCase& row, d2d::rules::Rng& spawn) {
    const int cls_row = row.cand_cls_kind == 0 ? kMinionBase
                      : row.cand_cls_kind == 1 ? kMinionVarRow
                      : row.cand_cls_kind == 2 ? kOtherRow
                                               : kRowLimit;
    const int safe_row = cls_row < kRowLimit ? cls_row : kOtherRow;
    Monster cand = make_monster(data, safe_row, subtile_center(kOriginX + row.dx), subtile_center(kOriginY + row.dy), spawn, 0);
    cand.type = cls_row;
    cand.id = 2;
    cand.align = row.cand_align;
    cand.boss = boss_from_kind(row.cand_boss_kind);
    cand.mode = row.cand_mode == 0 ? "DT" : row.cand_mode == 12 ? "DD" : "NU";

    const int max_fine = row.max_hp_pts * 256 + row.max_hp_frac;
    if (max_fine <= 0) {
        cand.stats.hit_points = 0;
        cand.max_life_frac = 0;
    } else {
        cand.stats.hit_points = (max_fine + 255) >> 8;
        cand.max_life_frac = cand.stats.hit_points * 256 - max_fine;
    }
    const int cur_fine = row.cur_hp_pts * 256 + row.cur_hp_frac;
    cand.set_life_fine(cur_fine);
    if (row.bloodlust) cand.curse = { kWhipSkill, 1, kNow + 5000 };
    return cand;
}

std::array<Foe, 1> make_foes(int searcher_align) {
    std::array<Foe, 1> foes{};
    foes[0].id = 99;
    foes[0].x = subtile_center(kOriginX);
    foes[0].y = subtile_center(kOriginY - 10);
    foes[0].size = 2;
    foes[0].alive = true;
    foes[0].threat = 14;
    foes[0].hostile = searcher_align == 2;
    return foes;
}

void verify_overseer_probe(int minion_base, std::size_t mon_bin_size, const Level& level, const MinionSearchCase& row,
                           int aip1, int aip2, int aip3, bool& got_hurt, bool& got_free, bool& got_counted) {
    d2d::test::TestData local = make_fixture(minion_base);
    if (mon_bin_size < local.data.mon_bin.size()) local.data.mon_bin.resize(mon_bin_size);
    auto& searcher_type = local.monster(kSearcherRow, "overseer");
    searcher_type.ai_name = "Overseer";
    searcher_type.size = 2;
    searcher_type.melee_rng = 2;
    searcher_type.can_walk = true;
    searcher_type.velocity = 4;
    local.data.mon_npc[kSearcherRow].shape = UnitShape::monster(2, false, false, false);
    searcher_type.skill[1] = "Bestow";
    searcher_type.sk_mode[1] = "S2";
    searcher_type.skill[2] = "OverseerWhip";
    searcher_type.sk_mode[2] = "S3";
    searcher_type.diff[0].aidist = 40;
    searcher_type.diff[0].aip = { 0, aip1, aip2, aip3, 0, 0, 0, 0 };

    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };
    const Crowd crowd;
    std::vector<Missile> shots;
    std::array<Foe, 1> foes = make_foes(row.searcher_align);

    Monster self = make_monster(local.data, kSearcherRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
    self.id = 1;
    self.aware = true;
    self.first_sight = true;
    self.align = row.searcher_align;

    std::vector<Monster> pack;
    pack.push_back(std::move(self));
    pack.push_back(make_candidate(local.data, row, spawn));

    monster_update(local.data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
    got_hurt = pack[0].skill == kBestowSkill && pack[0].skill_unit == 1 && pack[0].mode == "S2";
    got_free = pack[0].skill == kWhipSkill && pack[0].skill_unit == 1 && pack[0].mode == "S3";
    got_counted = pack[0].mode == "WL" && pack[0].unit.goal_y > subtile_center(kOriginY);
}

void test_bestow_heals_half_life_minion(const Level& level) {
    d2d::test::TestData fixture = make_fixture(kMinionBase);
    fixture.data.mon_seqs["S2"] = { { "S2", 0, 1 } };
    auto& overseer_type = fixture.monster(kSearcherRow, "overseer");
    overseer_type.ai_name = "Overseer";
    overseer_type.size = 2;
    overseer_type.melee_rng = 2;
    overseer_type.can_walk = true;
    overseer_type.skill[1] = "Bestow";
    overseer_type.sk_mode[1] = "S2";
    overseer_type.diff[0].aidist = 40;
    overseer_type.diff[0].aip = { 0, 100, 0, 20, 0, 0, 0, 0 };

    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };
    const Crowd crowd;
    std::vector<Missile> shots;
    std::array<Foe, 1> foes = make_foes(0);

    Monster self = make_monster(fixture.data, kSearcherRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
    self.id = 1;
    self.aware = true;
    self.first_sight = true;

    Monster minion = make_monster(fixture.data, kMinionBase, subtile_center(kOriginX + 5), subtile_center(kOriginY), spawn, 0);
    minion.id = 2;
    minion.stats.hit_points = 100;
    minion.max_life_frac = 0;
    minion.hit_points = 50;
    minion.life_frac = 128;   // 49 + 128/256: FUN_00621f20 sees 49 < 50
    const int initial_fine = minion.life_fine();

    std::vector<Monster> pack;
    pack.push_back(std::move(self));
    pack.push_back(std::move(minion));

    monster_update(fixture.data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
    assert(pack[0].skill == kBestowSkill && pack[0].skill_unit == 1 && pack[0].mode == "S2");

    for (std::uint32_t tick = 1; tick <= 20; ++tick) {
        monster_update(fixture.data, level, pack[0], foes, loop_rng, kNow + tick * 40, 0.04f, crowd, shots, pack);
        if (pack[1].life_fine() > initial_fine) break;
    }
    assert(pack[1].life_fine() == initial_fine + 20 * 256);
}

void test_shifted_and_short_mon_bin(const Level& level) {
    // 1) Shifted mon_bin[0x1c5] matches only the shifted base.
    constexpr int kShiftedBase = 0x1d0;
    const MinionSearchCase base_case{ 0, 0x240, 0x190, 0, 1, 0, 0, 0, 0, 2, 0, 20, 0, 100, 0, 1, 1, 1, "shifted" };
    {
        d2d::test::TestData fixture = make_fixture(kShiftedBase);
        fixture.monster(kShiftedBase, "shifted_minion", kShiftedBase).can_walk = true;
        auto& overseer_type = fixture.monster(kSearcherRow, "overseer");
        overseer_type.ai_name = "Overseer";
        overseer_type.size = 2;
        overseer_type.melee_rng = 2;
        overseer_type.can_walk = true;
        overseer_type.skill[1] = "Bestow";
        overseer_type.sk_mode[1] = "S2";
        overseer_type.diff[0].aidist = 40;
        overseer_type.diff[0].aip = { 0, 100, 0, 20, 0, 0, 0, 0 };

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        const Crowd crowd;
        std::vector<Missile> shots;
        std::array<Foe, 1> foes = make_foes(0);

        Monster self = make_monster(fixture.data, kSearcherRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        self.id = 1;
        self.aware = true;

        Monster unshifted = make_candidate(fixture.data, base_case, spawn);
        Monster shifted = make_candidate(fixture.data, base_case, spawn);
        shifted.id = 3;
        shifted.type = kShiftedBase;

        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        pack.push_back(std::move(unshifted));
        pack.push_back(std::move(shifted));

        monster_update(fixture.data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        assert(pack[0].skill == kBestowSkill && pack[0].skill_unit == 2);
    }

    // 2) Short mon_bin (< 0x1c6) and type == -1 safely find nothing without crashing.
    {
        bool hurt = false, free = false, counted = false;
        verify_overseer_probe(kMinionBase, 0x100, level, base_case, 100, 0, 30, hurt, free, counted);
        assert(!hurt && !free && !counted);

        d2d::test::TestData fixture = make_fixture(kMinionBase);
        auto& overseer_type = fixture.monster(kSearcherRow, "overseer");
        overseer_type.ai_name = "Overseer";
        overseer_type.size = 2;
        overseer_type.melee_rng = 2;
        overseer_type.can_walk = true;
        overseer_type.velocity = 4;
        fixture.data.mon_npc[kSearcherRow].shape = UnitShape::monster(2, false, false, false);
        overseer_type.skill[1] = "Bestow";
        overseer_type.sk_mode[1] = "S2";
        overseer_type.diff[0].aidist = 40;
        overseer_type.diff[0].aip = { 0, 100, 0, 30, 0, 0, 0, 0 };

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        const Crowd crowd;
        std::vector<Missile> shots;
        std::array<Foe, 1> foes = make_foes(0);

        std::vector<Monster> pack;
        pack.push_back(make_monster(fixture.data, kSearcherRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0));
        pack[0].id = 1;
        pack[0].aware = true;
        pack.push_back(make_candidate(fixture.data, base_case, spawn));
        pack[1].type = -1;

        monster_update(fixture.data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        assert(pack[0].skill != kBestowSkill && pack[0].skill_unit == -1);
    }
}

void test_independent_hurt_and_free_selection(const Level& level) {
    // First minion (champion at 40% HP) becomes kin (Bestow), while second (normal at 100% HP)
    // is the first non-special minion and becomes aid (OverseerWhip).
    d2d::test::TestData fixture = make_fixture(kMinionBase);
    auto& overseer_type = fixture.monster(kSearcherRow, "overseer");
    overseer_type.ai_name = "Overseer";
    overseer_type.size = 2;
    overseer_type.melee_rng = 2;
    overseer_type.can_walk = true;
    overseer_type.skill[1] = "Bestow";
    overseer_type.sk_mode[1] = "S2";
    overseer_type.skill[2] = "OverseerWhip";
    overseer_type.sk_mode[2] = "S3";
    overseer_type.diff[0].aidist = 40;

    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };
    const Crowd crowd;
    std::vector<Missile> shots;
    std::array<Foe, 1> foes = make_foes(0);

    const MinionSearchCase champ_hurt{ 0, 0x240, 0x190, 0, 1, 0, 0, 0, 2, 3, 0, 40, 0, 100, 0, 1, 1, 0, "champ_hurt" };
    const MinionSearchCase norm_free{ 0, 0x240, 0x190, 0, 1, 0, 0, 0, 0, 5, 0, 100, 0, 100, 0, 1, 0, 1, "norm_free" };

    // Probe Bestow -> picks pack[1] (champion)
    {
        overseer_type.diff[0].aip = { 0, 100, 0, 20, 0, 0, 0, 0 };
        std::vector<Monster> pack;
        pack.push_back(make_monster(fixture.data, kSearcherRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0));
        pack[0].id = 1;
        pack[0].aware = true;
        pack.push_back(make_candidate(fixture.data, champ_hurt, spawn));
        pack.push_back(make_candidate(fixture.data, norm_free, spawn));
        pack[2].id = 3;

        monster_update(fixture.data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        assert(pack[0].skill == kBestowSkill && pack[0].skill_unit == 1 && pack[0].mode == "S2");
    }

    // Probe OverseerWhip -> skips pack[1] (champion), picks pack[2] (normal)
    {
        overseer_type.diff[0].aip = { 0, 0, 100, 20, 0, 0, 0, 0 };
        std::vector<Monster> pack;
        pack.push_back(make_monster(fixture.data, kSearcherRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0));
        pack[0].id = 1;
        pack[0].aware = true;
        pack.push_back(make_candidate(fixture.data, champ_hurt, spawn));
        pack.push_back(make_candidate(fixture.data, norm_free, spawn));
        pack[2].id = 3;

        monster_update(fixture.data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        assert(pack[0].skill == kWhipSkill && pack[0].skill_unit == 2 && pack[0].mode == "S3");
    }

    // Mode-only liveness (FUN_0063ea40): NU at 0 fine HP is counted, while gone is skipped.
    {
        overseer_type.diff[0].aip = { 0, 0, 100, 30, 0, 0, 0, 0 };
        const MinionSearchCase zero_hp_nu{ 0, 0x240, 0x190, 0, 1, 0, 0, 0, 0, 3, 0, 0, 0, 100, 0, 1, 1, 1, "zero_hp_nu" };
        std::vector<Monster> pack;
        pack.push_back(make_monster(fixture.data, kSearcherRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0));
        pack[0].id = 1;
        pack[0].aware = true;

        Monster gone_cand = make_candidate(fixture.data, norm_free, spawn);
        gone_cand.id = 2;
        gone_cand.gone = true;
        gone_cand.unit.room_stamp = 2;

        Monster zero_cand = make_candidate(fixture.data, zero_hp_nu, spawn);
        zero_cand.id = 3;
        zero_cand.unit.room_stamp = 1;

        pack.push_back(std::move(gone_cand));
        pack.push_back(std::move(zero_cand));

        monster_update(fixture.data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        assert(pack[0].skill == kWhipSkill && pack[0].skill_unit == 2 && pack[0].mode == "S3");
    }
}

}   // namespace

int main() try {
    const Level overseer_level = make_open_level(d2d::rules::level_ids::kBloodyFoothills);
    const Level nihlathak_level = make_open_level(d2d::rules::level_ids::kHallsOfVaught);
    const Crowd crowd;
    std::ptrdiff_t checked = 0;

    for (const auto& row : kCases) {
        if (row.kind == 0) {
            bool got_hurt = false, got_free = false, got_counted = false, unused = false;
            verify_overseer_probe(kMinionBase, kRowLimit, overseer_level, row, 100, 0, 20, got_hurt, unused, unused);
            assert(got_hurt == (row.want_hurt != 0));
            verify_overseer_probe(kMinionBase, kRowLimit, overseer_level, row, 0, 100, 20, unused, got_free, unused);
            assert(got_free == (row.want_free != 0));
            verify_overseer_probe(kMinionBase, kRowLimit, overseer_level, row, 0, 0, 30, unused, unused, got_counted);
            assert(got_counted == (row.want_count != 0));
        } else {
            assert(row.kind == 1);
            d2d::test::TestData local = make_fixture(kMinionBase);
            auto& nihl_type = local.monster(kSearcherRow, "nihlathak");
            nihl_type.ai_name = "Nihlathak";
            nihl_type.size = 2;
            nihl_type.melee_rng = 2;
            nihl_type.can_walk = true;
            nihl_type.velocity = 4;
            local.data.mon_npc[kSearcherRow].shape = UnitShape::monster(2, false, false, false);
            nihl_type.skill[1] = "OverseerWhip";
            nihl_type.sk_mode[1] = "S3";
            nihl_type.diff[0].aidist = 40;
            nihl_type.diff[0].aip = { 0, 5, 0, 100, 0, 0, 0, 0 };

            d2d::rules::Rng spawn{ 0x5eed };
            d2d::rules::Rng loop_rng{ 7 };
            std::vector<Missile> shots;
            std::array<Foe, 1> foes = make_foes(row.searcher_align);

            Monster self = make_monster(local.data, kSearcherRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
            self.id = 1;
            self.aware = true;
            self.first_sight = true;
            self.align = row.searcher_align;

            std::vector<Monster> pack;
            pack.push_back(std::move(self));
            pack.push_back(make_candidate(local.data, row, spawn));

            monster_update(local.data, nihlathak_level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
            const bool got_free = pack[0].skill == kWhipSkill && pack[0].skill_unit == 1 && pack[0].mode == "S3";
            assert(got_free == (row.want_free != 0));
        }
        ++checked;
    }
    assert(checked == std::ssize(kCases));

    test_bestow_heals_half_life_minion(overseer_level);
    test_shifted_and_short_mon_bin(overseer_level);
    test_independent_hurt_and_free_selection(overseer_level);

    std::printf("test_minion_search: %td oracle cases + regression assertions passed\n", checked);
    return 0;
} catch (const std::exception& err) {
    std::fprintf(stderr, "test_minion_search failed: %s\n", err.what());
    return 1;
}
