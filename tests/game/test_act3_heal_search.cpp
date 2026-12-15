// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d FUN_005f7240 (ZakarumPriest heal_search) and FUN_005e0430 (HighPriest heal_search):
// - Skips DT / DD modes even when hit_points > 0 (FUN_0063ea40).
// - Uses life_fine() >> 8 / max_life_fine() >> 8 with max_hp <= 0 -> 0 (FUN_00621f20).
// - Bounds-checked mon_bin (235, 238) and candidate MonType bounds checks.
// - ZakarumPriest excludes self and takes the last match; HighPriest includes self and picks lowest life %.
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

struct HealSearchCase {
    int kind;
    int is_self;
    int cand_cls_kind;
    int cand_mode;
    int searcher_align;
    int cand_align;
    int dx;
    int dy;
    int cur_hp_pts;
    int cur_hp_frac;
    int max_hp_pts;
    int max_hp_frac;
    int want_found;
    const char* name;
};

constexpr HealSearchCase kCases[] = {
#include "../act3_heal_search_cases.inc"
};

constexpr int kHealSkill = 289;
constexpr int kPriestRow = 237;
constexpr int kZealotBase = 235;
constexpr int kCantorBase = 238;
constexpr int kCouncilRow = 240;
constexpr int kZealotVarRow = 260;
constexpr int kCantorVarRow = 261;
constexpr int kOtherRow = 262;
constexpr int kRowLimit = 270;
constexpr int kMapTiles = 50;
constexpr int kOriginX = 100;
constexpr int kOriginY = 100;
constexpr std::uint32_t kNow = 40000;

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }

d2d::rules::Rng find_priest_roll_seed() {
    for (std::uint32_t seed = 1;; ++seed) {
        d2d::rules::Rng probe{ seed };
        if (probe(100) < 25) return d2d::rules::Rng{ seed };
    }
}

Level make_open_level(int id) {
    Level level;
    level.id = id;
    level.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
    level.walk.assign(std::size_t(kMapTiles * 5 * kMapTiles * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });
    return level;
}

d2d::test::TestData make_fixture(int zealot_base, int cantor_base, bool empty_bin = false) {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    if (!empty_bin) {
        data.mon_bin.resize(kRowLimit);
        for (int idx = 0; idx < kRowLimit; ++idx) data.mon_bin[std::size_t(idx)] = std::size_t(idx);
        if (zealot_base >= 0) data.mon_bin[235] = std::size_t(zealot_base);
        if (cantor_base >= 0) data.mon_bin[238] = std::size_t(cantor_base);
    }
    data.monsters.types.resize(kRowLimit);
    data.mon_npc.resize(kRowLimit);
    fixture.mon_level(1, 100, 10, 10, 10);

    auto& heal = fixture.skill(kHealSkill, "ZakarumHeal");
    heal.srvdofunc = d2d::rules::ServerDoFunction::kBestow;
    heal.calc[0].code = { { d2d::rules::Calc::Const, 20 } };
    heal.calc[1].code = { { d2d::rules::Calc::Const, 20 } };

    auto setup_mon = [&](int row, const char* id, int base) {
        auto& type = fixture.monster(row, id, base);
        type.size = 1;
        type.can_walk = true;
        type.velocity = 4;
        data.mon_npc[std::size_t(row)].shape = UnitShape::monster(1, false, false, false);
        return &type;
    };

    const int eff_z = zealot_base >= 0 ? zealot_base : kZealotBase;
    const int eff_c = cantor_base >= 0 ? cantor_base : kCantorBase;
    setup_mon(eff_z, "zakarumzealot1", eff_z);
    setup_mon(eff_c, "cantor1", eff_c);
    setup_mon(kZealotVarRow, "zakarumzealot2", eff_z);
    setup_mon(kCantorVarRow, "cantor2", eff_c);
    setup_mon(kOtherRow, "other_mon", 0x10);
    return fixture;
}

int class_row_for(int cls_kind) {
    switch (cls_kind) {
        case 0: return kZealotBase;
        case 1: return kCantorBase;
        case 2: return kZealotVarRow;
        case 3: return kCantorVarRow;
        case 4: return kOtherRow;
        default: return kRowLimit;
    }
}

void apply_hp_and_mode(Monster& unit, int mode, int cur_pts, int cur_frac, int max_pts, int max_frac) {
    unit.mode = mode == 0 ? "DT" : mode == 12 ? "DD" : "NU";
    const int max_fine = max_pts * 256 + max_frac;
    if (max_fine <= 0) {
        unit.stats.hit_points = 0;
        unit.max_life_frac = 0;
    } else {
        unit.stats.hit_points = (max_fine + 255) >> 8;
        unit.max_life_frac = unit.stats.hit_points * 256 - max_fine;
    }
    const int cur_fine = cur_pts * 256 + cur_frac;
    unit.set_life_fine(cur_fine);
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

void run_oracle_case(const HealSearchCase& row, const Level& priest_level, const Level& council_level,
                     const d2d::rules::Rng& priest_seed) {
    d2d::test::TestData fixture = make_fixture(kZealotBase, kCantorBase);
    auto& data = fixture.data;
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };
    const Crowd crowd;
    std::vector<Missile> shots;
    std::array<Foe, 1> foes = make_foes(row.searcher_align);

    const int searcher_row = row.is_self && row.kind == 0 ? class_row_for(row.cand_cls_kind) : (row.kind == 0 ? kPriestRow : kCouncilRow);
    const int safe_searcher = searcher_row < kRowLimit ? searcher_row : kOtherRow;
    auto& searcher_type = fixture.monster(safe_searcher, row.kind == 0 ? "cantor_searcher" : "council1",
                                          safe_searcher == kCantorVarRow ? kCantorBase : safe_searcher == kZealotVarRow ? kZealotBase : safe_searcher);
    searcher_type.ai_name = row.kind == 0 ? "ZakarumPriest" : "HighPriest";
    searcher_type.size = 2;
    searcher_type.melee_rng = 2;
    searcher_type.can_walk = true;
    searcher_type.velocity = 4;
    data.mon_npc[std::size_t(safe_searcher)].shape = UnitShape::monster(2, false, false, false);
    searcher_type.diff[0].aidist = 60;
    if (row.kind == 0) {
        searcher_type.skill[0] = "ZakarumHeal";
        searcher_type.sk_mode[0] = "S1";
        searcher_type.diff[0].aip = { 0, 0, 0, 0, 0, 15, 0, 0 };
    } else {
        searcher_type.skill[1] = "ZakarumHeal";
        searcher_type.sk_mode[1] = "S1";
        searcher_type.diff[0].aip = { 0, 100, 100, 0, 0, 0, 0, 0 };
    }

    Monster self = make_monster(data, safe_searcher, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
    self.type = safe_searcher;
    self.id = 1;
    self.aware = true;
    self.first_sight = true;
    self.align = row.searcher_align;
    self.seed = priest_seed;

    std::vector<Monster> pack;
    if (row.is_self) {
        apply_hp_and_mode(self, row.cand_mode, row.cur_hp_pts, row.cur_hp_frac, row.max_hp_pts, row.max_hp_frac);
        pack.push_back(std::move(self));
    } else {
        pack.push_back(std::move(self));
        const int cand_row = class_row_for(row.cand_cls_kind);
        const int safe_cand = cand_row < kRowLimit ? cand_row : kOtherRow;
        Monster cand = make_monster(data, safe_cand, subtile_center(kOriginX + row.dx), subtile_center(kOriginY + row.dy), spawn, 0);
        cand.type = cand_row;
        cand.id = 2;
        cand.align = row.cand_align;
        apply_hp_and_mode(cand, row.cand_mode, row.cur_hp_pts, row.cur_hp_frac, row.max_hp_pts, row.max_hp_frac);
        pack.push_back(std::move(cand));
    }

    const Level& level = row.kind == 0 ? priest_level : council_level;
    monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
    const int expected_unit = row.is_self ? 0 : 1;
    const bool healed = pack[0].skill == kHealSkill && pack[0].skill_unit == expected_unit && pack[0].mode == "S1";
    assert(healed == (row.want_found != 0));
}

void test_tie_breaking_and_selection_rules(const Level& priest_level, const Level& council_level, const d2d::rules::Rng& priest_seed) {
    // 1) ZakarumPriest picks the LAST matching ally in near order (bugs.md #22).
    {
        d2d::test::TestData fixture = make_fixture(kZealotBase, kCantorBase);
        auto& priest_type = fixture.monster(kPriestRow, "cantor_p");
        priest_type.ai_name = "ZakarumPriest";
        priest_type.size = 2;
        priest_type.melee_rng = 2;
        priest_type.can_walk = true;
        priest_type.velocity = 4;
        fixture.data.mon_npc[kPriestRow].shape = UnitShape::monster(2, false, false, false);
        priest_type.skill[0] = "ZakarumHeal";
        priest_type.sk_mode[0] = "S1";
        priest_type.diff[0].aidist = 60;
        priest_type.diff[0].aip = { 0, 0, 0, 0, 0, 20, 0, 0 };

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        const Crowd crowd;
        std::vector<Missile> shots;
        std::array<Foe, 1> foes = make_foes(0);

        std::vector<Monster> pack;
        pack.push_back(make_monster(fixture.data, kPriestRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0));
        pack[0].id = 1;
        pack[0].aware = true;
        pack[0].seed = priest_seed;

        Monster first = make_monster(fixture.data, kZealotBase, subtile_center(kOriginX + 2), subtile_center(kOriginY), spawn, 0);
        first.id = 2;
        first.unit.room_stamp = 1;
        apply_hp_and_mode(first, 1, 50, 0, 100, 0);   // visited second (50% > 20%)

        Monster second = make_monster(fixture.data, kCantorBase, subtile_center(kOriginX + 4), subtile_center(kOriginY), spawn, 0);
        second.id = 3;
        second.unit.room_stamp = 2;
        apply_hp_and_mode(second, 1, 20, 0, 100, 0);  // visited first (lower HP, overwritten by first)

        pack.push_back(std::move(first));   // stamp 1 (processed after stamp 2 in near_order)
        pack.push_back(std::move(second));  // stamp 2 (processed first in near_order)

        monster_update(fixture.data, priest_level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        assert(pack[0].skill == kHealSkill && pack[0].skill_unit == 1);
    }

    // 2) HighPriest picks strictly lowest whole-HP % (< weakest), breaking equal ties in favor of first visited.
    {
        d2d::test::TestData fixture = make_fixture(kZealotBase, kCantorBase);
        auto& council_type = fixture.monster(kCouncilRow, "council1");
        council_type.ai_name = "HighPriest";
        council_type.size = 2;
        council_type.melee_rng = 2;
        council_type.can_walk = true;
        council_type.velocity = 4;
        fixture.data.mon_npc[kCouncilRow].shape = UnitShape::monster(2, false, false, false);
        council_type.skill[1] = "ZakarumHeal";
        council_type.sk_mode[1] = "S1";
        council_type.diff[0].aidist = 60;
        council_type.diff[0].aip = { 0, 100, 100, 0, 0, 0, 0, 0 };

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        const Crowd crowd;
        std::vector<Missile> shots;
        std::array<Foe, 1> foes = make_foes(0);

        std::vector<Monster> pack;
        pack.push_back(make_monster(fixture.data, kCouncilRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0));
        pack[0].id = 1;
        pack[0].aware = true;
        pack[0].unit.room_stamp = 1;
        apply_hp_and_mode(pack[0], 1, 50, 0, 100, 0);

        Monster weakest_mon = make_monster(fixture.data, kOtherRow, subtile_center(kOriginX + 3), subtile_center(kOriginY), spawn, 0);
        weakest_mon.id = 2;
        weakest_mon.unit.room_stamp = 2;
        apply_hp_and_mode(weakest_mon, 1, 30, 0, 100, 0);

        Monster equal_mon = make_monster(fixture.data, kOtherRow, subtile_center(kOriginX + 5), subtile_center(kOriginY), spawn, 0);
        equal_mon.id = 3;
        equal_mon.unit.room_stamp = 3;
        apply_hp_and_mode(equal_mon, 1, 30, 200, 100, 0);  // also 30% whole HP -> does NOT replace 30%

        pack.push_back(std::move(equal_mon));    // pack[1], stamp 3 (visited first)
        pack.push_back(std::move(weakest_mon));  // pack[2], stamp 2 (visited second, still 30% -> does not replace pack[1])

        monster_update(fixture.data, council_level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        assert(pack[0].skill == kHealSkill && pack[0].skill_unit == 1);
    }

    // 3) Mode-only liveness (FUN_0063ea40): a non-self NU ally at 0 fine HP is selected, whereas gone is skipped.
    {
        d2d::test::TestData fixture = make_fixture(kZealotBase, kCantorBase);
        auto& priest_type = fixture.monster(kPriestRow, "cantor_p");
        priest_type.ai_name = "ZakarumPriest";
        priest_type.size = 2;
        priest_type.melee_rng = 2;
        priest_type.can_walk = true;
        priest_type.velocity = 4;
        fixture.data.mon_npc[kPriestRow].shape = UnitShape::monster(2, false, false, false);
        priest_type.skill[0] = "ZakarumHeal";
        priest_type.sk_mode[0] = "S1";
        priest_type.diff[0].aidist = 60;
        priest_type.diff[0].aip = { 0, 0, 0, 0, 0, 20, 0, 0 };

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        const Crowd crowd;
        std::vector<Missile> shots;
        std::array<Foe, 1> foes = make_foes(0);

        std::vector<Monster> pack;
        pack.push_back(make_monster(fixture.data, kPriestRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0));
        pack[0].id = 1;
        pack[0].aware = true;
        pack[0].seed = priest_seed;

        Monster zero_hp = make_monster(fixture.data, kZealotBase, subtile_center(kOriginX + 2), subtile_center(kOriginY), spawn, 0);
        zero_hp.id = 2;
        zero_hp.unit.room_stamp = 1;
        apply_hp_and_mode(zero_hp, 1, 0, 0, 100, 0);

        Monster gone_ally = make_monster(fixture.data, kCantorBase, subtile_center(kOriginX + 4), subtile_center(kOriginY), spawn, 0);
        gone_ally.id = 3;
        gone_ally.unit.room_stamp = 2;
        gone_ally.gone = true;
        apply_hp_and_mode(gone_ally, 1, 20, 0, 100, 0);

        pack.push_back(std::move(zero_hp));
        pack.push_back(std::move(gone_ally));

        monster_update(fixture.data, priest_level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        assert(pack[0].skill == kHealSkill && pack[0].skill_unit == 1);
    }
}

void test_mon_bin_shift_and_bounds(const Level& priest_level, const d2d::rules::Rng& priest_seed) {
    // 1) Shifted mon_bin (235 -> 250) selects shifted row and rejects unshifted row 235.
    {
        constexpr int kShiftedZealot = 250;
        d2d::test::TestData fixture = make_fixture(kShiftedZealot, kCantorBase);
        auto& priest_type = fixture.monster(kPriestRow, "cantor_p");
        priest_type.ai_name = "ZakarumPriest";
        priest_type.size = 2;
        priest_type.melee_rng = 2;
        priest_type.can_walk = true;
        priest_type.velocity = 4;
        fixture.data.mon_npc[kPriestRow].shape = UnitShape::monster(2, false, false, false);
        priest_type.skill[0] = "ZakarumHeal";
        priest_type.sk_mode[0] = "S1";
        priest_type.diff[0].aidist = 60;
        priest_type.diff[0].aip = { 0, 0, 0, 0, 0, 20, 0, 0 };

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        const Crowd crowd;
        std::vector<Missile> shots;
        std::array<Foe, 1> foes = make_foes(0);

        std::vector<Monster> pack;
        pack.push_back(make_monster(fixture.data, kPriestRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0));
        pack[0].id = 1;
        pack[0].aware = true;
        pack[0].seed = priest_seed;
        pack[0].unit.room_stamp = 1;

        Monster unshifted = make_monster(fixture.data, kOtherRow, subtile_center(kOriginX + 2), subtile_center(kOriginY), spawn, 0);
        fixture.monster(kZealotBase, "old_zealot", kZealotBase);
        unshifted.type = kZealotBase;
        unshifted.id = 2;
        unshifted.unit.room_stamp = 2;
        apply_hp_and_mode(unshifted, 1, 20, 0, 100, 0);

        Monster shifted = make_monster(fixture.data, kShiftedZealot, subtile_center(kOriginX + 3), subtile_center(kOriginY), spawn, 0);
        shifted.id = 3;
        shifted.unit.room_stamp = 3;
        apply_hp_and_mode(shifted, 1, 20, 0, 100, 0);

        pack.push_back(std::move(unshifted));
        pack.push_back(std::move(shifted));

        monster_update(fixture.data, priest_level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        assert(pack[0].skill == kHealSkill && pack[0].skill_unit == 2);
    }

    // 2) Short mon_bin (< 235) and other.type == -1 safely select nothing; empty mon_bin falls back to raw 235.
    {
        d2d::test::TestData short_fix = make_fixture(kZealotBase, kCantorBase);
        short_fix.data.mon_bin.resize(100);
        auto& priest_type = short_fix.monster(kPriestRow, "cantor_p");
        priest_type.ai_name = "ZakarumPriest";
        priest_type.size = 2;
        priest_type.melee_rng = 2;
        priest_type.can_walk = true;
        priest_type.velocity = 4;
        short_fix.data.mon_npc[kPriestRow].shape = UnitShape::monster(2, false, false, false);
        priest_type.skill[0] = "ZakarumHeal";
        priest_type.sk_mode[0] = "S1";
        priest_type.diff[0].aidist = 60;
        priest_type.diff[0].aip = { 0, 0, 0, 0, 0, 20, 0, 0 };

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        const Crowd crowd;
        std::vector<Missile> shots;
        std::array<Foe, 1> foes = make_foes(0);

        std::vector<Monster> pack;
        pack.push_back(make_monster(short_fix.data, kPriestRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0));
        pack[0].id = 1;
        pack[0].aware = true;
        pack[0].seed = priest_seed;
        pack.push_back(make_monster(short_fix.data, kZealotBase, subtile_center(kOriginX + 2), subtile_center(kOriginY), spawn, 0));
        pack[1].id = 2;
        apply_hp_and_mode(pack[1], 1, 20, 0, 100, 0);
        pack.push_back(make_monster(short_fix.data, kZealotBase, subtile_center(kOriginX + 3), subtile_center(kOriginY), spawn, 0));
        pack[2].id = 3;
        pack[2].type = -1;
        apply_hp_and_mode(pack[2], 1, 20, 0, 100, 0);

        monster_update(short_fix.data, priest_level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        assert(pack[0].skill != kHealSkill && pack[0].skill_unit == -1);
    }

    {
        d2d::test::TestData empty_fix = make_fixture(kZealotBase, kCantorBase, true);
        auto& priest_type = empty_fix.monster(kPriestRow, "cantor_p");
        priest_type.ai_name = "ZakarumPriest";
        priest_type.size = 2;
        priest_type.melee_rng = 2;
        priest_type.can_walk = true;
        priest_type.velocity = 4;
        empty_fix.data.mon_npc[kPriestRow].shape = UnitShape::monster(2, false, false, false);
        priest_type.skill[0] = "ZakarumHeal";
        priest_type.sk_mode[0] = "S1";
        priest_type.diff[0].aidist = 60;
        priest_type.diff[0].aip = { 0, 0, 0, 0, 0, 20, 0, 0 };

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        const Crowd crowd;
        std::vector<Missile> shots;
        std::array<Foe, 1> foes = make_foes(0);

        std::vector<Monster> pack;
        pack.push_back(make_monster(empty_fix.data, kPriestRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0));
        pack[0].id = 1;
        pack[0].aware = true;
        pack[0].seed = priest_seed;
        pack.push_back(make_monster(empty_fix.data, kZealotBase, subtile_center(kOriginX + 2), subtile_center(kOriginY), spawn, 0));
        pack[1].id = 2;
        apply_hp_and_mode(pack[1], 1, 20, 0, 100, 0);

        monster_update(empty_fix.data, priest_level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        assert(pack[0].skill == kHealSkill && pack[0].skill_unit == 1);
    }
}

}   // namespace

int main() try {
    const Level priest_level = make_open_level(d2d::rules::level_ids::kKurastBazaar);
    const Level council_level = make_open_level(d2d::rules::level_ids::kTravincal);
    const d2d::rules::Rng priest_seed = find_priest_roll_seed();
    std::ptrdiff_t checked = 0;

    for (const auto& row : kCases) {
        run_oracle_case(row, priest_level, council_level, priest_seed);
        ++checked;
    }
    assert(checked == std::ssize(kCases));

    test_tie_breaking_and_selection_rules(priest_level, council_level, priest_seed);
    test_mon_bin_shift_and_bounds(priest_level, priest_seed);

    std::printf("test_act3_heal_search: %td oracle cases + regression assertions passed\n", checked);
    return 0;
} catch (const std::exception& err) {
    std::fprintf(stderr, "test_act3_heal_search failed: %s\n", err.what());
    return 1;
}
