// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock game.exe 1.14d Act 2 unit searches:
// - Panther (FUN_005b0d00): matches BaseId and !FUN_0063ea40 (DT/DD mode only).
// - SandRaider (FUN_005f06b0): requires align == 0 and !FUN_0063ea40 (DT/DD mode only).
// - GreaterMummy / Radament (FUN_005f2a00 / FUN_005f2b10): checks friends() and
//   align != 2, skips spent/shattered corpses before counting in_reach, skips
//   champions/uniques/superuniques for non-Radament mummies, resolves Radament via
//   bounds-checked mon_bin[0xe5], and uses 256ths life inequality (!DT) vs DD corpse.
// Zero-MPQ regression test using d2d::test::TestData.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <montypes.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <uniques.hpp>

#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct Act2SearchCase {
    int kind;
    int searcher_align;
    int cand_same_base;
    int cand_align;
    int cand_mode;
    int cand_boss;
    int cand_spent;
    int cur_fine;
    int max_fine;
    int cand_undead;
    int want_found;
    int want_in_reach;
    int want_kind;
    const char* name;
};

constexpr Act2SearchCase kCases[] = {
#include "../act2_search_cases.inc"
};

constexpr int kRaiseSkill = 228;
constexpr int kHealSkill = 229;
constexpr int kOtherBaseRow = 12;
constexpr int kMummyRow = 30;
constexpr int kRadamentRow = d2d::rules::monster_ids::kRadament;
constexpr int kRowLimit = kRadamentRow + 32;
constexpr int kMapTiles = 30;
constexpr int kOriginX = 50;
constexpr int kOriginY = 50;
constexpr int kCandX = 65;   // 15 subtiles east (squared 225 <= 25^2, > aip3^2=25)
constexpr int kCandY = 50;

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }
int subtile_of(float pos) { return int(std::floor(pos * 5.f)); }

Level make_level() {
    Level level;
    level.id = d2d::rules::level_ids::kRockyWaste;
    level.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
    level.walk.assign(std::size_t(kMapTiles * 5 * kMapTiles * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });
    return level;
}

void init_mummy_data(d2d::test::TestData& fixture, int row_limit) {
    auto& data = fixture.data;
    data.mon_bin.resize(std::size_t(row_limit));
    for (int i = 0; i < row_limit; ++i) data.mon_bin[std::size_t(i)] = std::size_t(i);
    data.monsters.types.resize(std::size_t(row_limit));
    data.mon_npc.resize(std::size_t(row_limit));
    fixture.mon_level(1, 100, 10, 10, 10);

    auto& raise_skill = fixture.skill(kRaiseSkill, "Resurrect2");
    raise_skill.srvdofunc = d2d::rules::ServerDoFunction(97);
    data.mon_seqs["S1"] = { { "S1", 0, 1 } };

    auto& heal_skill = fixture.skill(kHealSkill, "Bestow");
    heal_skill.srvdofunc = d2d::rules::ServerDoFunction::kBestow;
}

void apply_hp_and_mode(Monster& unit, int mode_id, int cur_fine, int max_fine) {
    unit.stats.hit_points = int((std::int64_t(max_fine) + 255) >> 8);
    unit.max_life_frac = int(std::int64_t(unit.stats.hit_points) * 256 - max_fine);
    unit.set_life_fine(cur_fine);
    unit.mode = mode_id == 0 ? "DT" : mode_id == 12 ? "DD" : "NU";
}

void setup_mummy_type(d2d::test::TestData& fixture, int row, const std::string& id, int aip4 = 25) {
    auto& mummy_type = fixture.monster(row, id);
    mummy_type.ai_name = "GreaterMummy";
    mummy_type.size = 2;
    mummy_type.can_walk = true;
    mummy_type.velocity = 4;
    mummy_type.skill[0] = "Resurrect2";
    mummy_type.sk_mode[0] = "S1";
    mummy_type.skill[1] = "Bestow";
    mummy_type.sk_mode[1] = "S1";
    mummy_type.diff[0].aidist = 40;
    mummy_type.diff[0].aip = { 0, 100, 100, 0, aip4, 0, 0, 0 };
}

std::array<Foe, 1> make_foes(int align) {
    std::array<Foe, 1> foes{};
    foes[0].x = subtile_center(kOriginX);
    foes[0].y = subtile_center(kOriginY - 10);
    foes[0].size = 2;
    foes[0].alive = true;
    foes[0].threat = 14;
    foes[0].hostile = align == 2;
    return foes;
}

void test_gone_and_oob_skips(const Level& level, const Crowd& crowd) {
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng game_rng{ 7 };
    std::vector<Missile> shots;

    // Panther skips gone=true monsters even when same BaseId and NU.
    {
        d2d::test::TestData fixture;
        init_mummy_data(fixture, kRowLimit);
        auto& panther_type = fixture.monster(10, "panther1");
        panther_type.ai_name = "PantherWoman";
        panther_type.size = 2;
        panther_type.can_walk = true;
        panther_type.velocity = 4;
        panther_type.diff[0].aidist = 40;
        panther_type.diff[0].aip = { 0, 0, 5, 10, 0, 0, 0, 0 };

        auto foes = make_foes(0);
        std::vector<Monster> pack;
        Monster self = make_monster(fixture.data, 10, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;

        Monster gone_kin = make_monster(fixture.data, 10, subtile_center(kCandX), subtile_center(kCandY), spawn, 0);
        gone_kin.id = 2;
        gone_kin.gone = true;

        pack.push_back(std::move(self));
        pack.push_back(std::move(gone_kin));
        monster_update(fixture.data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        const bool walked_to_kin = pack[0].mode == "WL" && subtile_of(pack[0].unit.goal_x) == kCandX;
        assert(!walked_to_kin);
    }

    // SandRaider skips gone=true monsters even when align == 0 and NU.
    {
        d2d::test::TestData fixture;
        init_mummy_data(fixture, kRowLimit);
        auto& raider_type = fixture.monster(20, "sand_raider1");
        raider_type.ai_name = "SandRaider";
        raider_type.size = 2;
        raider_type.can_walk = true;
        raider_type.velocity = 4;
        raider_type.diff[0].aidist = 40;
        raider_type.diff[0].aip = { 100, 0, 0, 0, 50, 0, 0, 0 };

        auto& other_type = fixture.monster(kOtherBaseRow, "other1");
        other_type.can_walk = true;

        auto foes = make_foes(0);
        std::vector<Monster> pack;
        Monster self = make_monster(fixture.data, 20, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;
        self.stats.hit_points = 100;
        self.hit_points = 50;

        Monster gone_ally = make_monster(fixture.data, kOtherBaseRow, subtile_center(kCandX), subtile_center(kCandY), spawn, 0);
        gone_ally.id = 2;
        gone_ally.align = 0;
        gone_ally.gone = true;

        pack.push_back(std::move(self));
        pack.push_back(std::move(gone_ally));
        monster_update(fixture.data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        const bool walked_to_kin = pack[0].mode == "WL" && subtile_of(pack[0].unit.goal_x) == kCandX;
        assert(!walked_to_kin);
    }

    // GreaterMummy skips gone=true and out-of-bounds other.type without counting in_reach.
    {
        d2d::test::TestData fixture;
        init_mummy_data(fixture, kRowLimit);
        setup_mummy_type(fixture, kMummyRow, "unraveler1");
        auto& cand_type = fixture.monster(kOtherBaseRow, "skeleton1");
        cand_type.ai_name = "Skeleton";
        cand_type.can_walk = true;
        cand_type.low_undead = true;
        cand_type.undead = true;

        auto foes = make_foes(0);
        std::vector<Monster> pack;
        Monster self = make_monster(fixture.data, kMummyRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;

        Monster gone_skel = make_monster(fixture.data, kOtherBaseRow, subtile_center(kCandX), subtile_center(kCandY), spawn, 0);
        gone_skel.id = 2;
        gone_skel.gone = true;
        apply_hp_and_mode(gone_skel, 1, 12800, 25600);

        Monster oob_neg = make_monster(fixture.data, kOtherBaseRow, subtile_center(kCandX), subtile_center(kCandY), spawn, 0);
        oob_neg.id = 3;
        oob_neg.type = -1;

        Monster oob_high = make_monster(fixture.data, kOtherBaseRow, subtile_center(kCandX), subtile_center(kCandY), spawn, 0);
        oob_high.id = 4;
        oob_high.type = kRowLimit + 10;

        pack.push_back(std::move(self));
        pack.push_back(std::move(gone_skel));
        pack.push_back(std::move(oob_neg));
        pack.push_back(std::move(oob_high));
        monster_update(fixture.data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        assert(pack[0].skill == -1 && pack[0].mode == "WL" && pack[0].move_pct == 50);
    }
}

void test_radament_mon_bin_variants(const Level& level, const Crowd& crowd) {
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng game_rng{ 7 };
    std::vector<Missile> shots;

    // Shifted mon_bin[kRadament] -> Radament rules (hUndead corpse + aip5 + 10 reach) apply at mapped row.
    {
        constexpr int kShiftedRadamentRow = kRadamentRow + 15;
        d2d::test::TestData fixture;
        init_mummy_data(fixture, kRowLimit);
        fixture.data.mon_bin[std::size_t(kRadamentRow)] = std::size_t(kShiftedRadamentRow);
        setup_mummy_type(fixture, kShiftedRadamentRow, "radament_shifted", 10);

        auto& hundead = fixture.monster(kOtherBaseRow, "vampire1");
        hundead.ai_name = "Vampire";
        hundead.can_walk = true;
        hundead.low_undead = false;
        hundead.undead = true;

        auto foes = make_foes(0);
        Monster self = make_monster(fixture.data, kShiftedRadamentRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;

        // 15 subtiles away: within aip5+10=20, outside plain GreaterMummy aip5=10.
        Monster corpse = make_monster(fixture.data, kOtherBaseRow, subtile_center(kCandX), subtile_center(kCandY), spawn, 0);
        corpse.id = 2;
        apply_hp_and_mode(corpse, 12, 0, 25600);

        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        pack.push_back(std::move(corpse));
        monster_update(fixture.data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        assert(pack[0].skill == kRaiseSkill);
    }

    // Short non-empty mon_bin shorter than kRadament does not match kRadament row as Radament.
    {
        d2d::test::TestData fixture;
        init_mummy_data(fixture, kRowLimit);
        fixture.data.mon_bin.resize(40);
        setup_mummy_type(fixture, kRadamentRow, "radament_short_bin", 10);

        auto& hundead = fixture.monster(kOtherBaseRow, "vampire1");
        hundead.ai_name = "Vampire";
        hundead.can_walk = true;
        hundead.low_undead = false;
        hundead.undead = true;

        auto foes = make_foes(0);
        Monster self = make_monster(fixture.data, kRadamentRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;

        Monster corpse = make_monster(fixture.data, kOtherBaseRow, subtile_center(kCandX), subtile_center(kCandY), spawn, 0);
        corpse.id = 2;
        apply_hp_and_mode(corpse, 12, 0, 25600);

        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        pack.push_back(std::move(corpse));
        monster_update(fixture.data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        assert(pack[0].skill == -1 && pack[0].mode == "WL" && pack[0].move_pct == 50);
    }

    // Empty mon_bin falls back to raw kRadament row id.
    {
        d2d::test::TestData fixture;
        init_mummy_data(fixture, kRowLimit);
        fixture.data.mon_bin.clear();
        setup_mummy_type(fixture, kRadamentRow, "radament_empty_bin", 10);

        auto& hundead = fixture.monster(kOtherBaseRow, "vampire1");
        hundead.ai_name = "Vampire";
        hundead.can_walk = true;
        hundead.low_undead = false;
        hundead.undead = true;

        auto foes = make_foes(0);
        Monster self = make_monster(fixture.data, kRadamentRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;

        Monster corpse = make_monster(fixture.data, kOtherBaseRow, subtile_center(kCandX), subtile_center(kCandY), spawn, 0);
        corpse.id = 2;
        apply_hp_and_mode(corpse, 12, 0, 25600);

        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        pack.push_back(std::move(corpse));
        monster_update(fixture.data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        assert(pack[0].skill == kRaiseSkill);
    }
}

}   // namespace

int main() try {
    constexpr int kPantherRow = 10;
    constexpr int kPantherAltRow = 11;
    constexpr int kRaiderRow = 20;

    const Level level = make_level();
    const Crowd crowd;
    std::ptrdiff_t checked = 0;

    for (const auto& row : kCases) {
        d2d::test::TestData fixture;
        init_mummy_data(fixture, kRowLimit);
        auto& data = fixture.data;
        auto foes = make_foes(row.searcher_align);

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        std::vector<Missile> shots;
        std::vector<Monster> pack;
        constexpr std::uint32_t kNow = 40000;

        if (row.kind == 0) {
            auto& panther_type = fixture.monster(kPantherRow, "panther1");
            panther_type.ai_name = "PantherWoman";
            panther_type.size = 2;
            panther_type.can_walk = true;
            panther_type.velocity = 4;
            panther_type.diff[0].aidist = 40;
            panther_type.diff[0].aip = { 0, 0, 5, 10, 0, 0, 0, 0 };

            auto& alt_type = fixture.monster(kPantherAltRow, "panther2", kPantherRow);
            alt_type.ai_name = "PantherWoman";
            alt_type.can_walk = true;

            auto& other_type = fixture.monster(kOtherBaseRow, "sander");
            other_type.ai_name = "Mummy";
            other_type.can_walk = true;

            const int cand_row = row.cand_same_base ? kPantherAltRow : kOtherBaseRow;
            Monster self = make_monster(data, kPantherRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
            self.id = 1;
            self.aware = true;
            self.first_sight = true;
            self.align = row.searcher_align;

            Monster cand = make_monster(data, cand_row, subtile_center(kCandX), subtile_center(kCandY), spawn, 0);
            cand.id = 2;
            cand.align = row.cand_align;
            apply_hp_and_mode(cand, row.cand_mode, row.cur_fine, row.max_fine);

            pack.push_back(std::move(self));
            pack.push_back(std::move(cand));
            monster_update(data, level, pack[0], foes, game_rng, kNow, 0.04f, crowd, shots, pack);
            const bool walked_to_kin = pack[0].mode == "WL" && subtile_of(pack[0].unit.goal_x) == kCandX;
            assert(walked_to_kin == (row.want_found != 0));
        } else if (row.kind == 1) {
            auto& raider_type = fixture.monster(kRaiderRow, "sand_raider1");
            raider_type.ai_name = "SandRaider";
            raider_type.size = 2;
            raider_type.can_walk = true;
            raider_type.velocity = 4;
            raider_type.diff[0].aidist = 40;
            // aip[0] = 100 % flee threshold when damaged; aip[4] = 50 skips state==aip[4] idle.
            raider_type.diff[0].aip = { 100, 0, 0, 0, 50, 0, 0, 0 };

            auto& other_type = fixture.monster(kOtherBaseRow, "other1");
            other_type.can_walk = true;

            Monster self = make_monster(data, kRaiderRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
            self.id = 1;
            self.aware = true;
            self.first_sight = true;
            self.align = row.searcher_align;
            self.stats.hit_points = 100;
            self.hit_points = 50;

            Monster cand = make_monster(data, kOtherBaseRow, subtile_center(kCandX), subtile_center(kCandY), spawn, 0);
            cand.id = 2;
            cand.align = row.cand_align;
            apply_hp_and_mode(cand, row.cand_mode, row.cur_fine, row.max_fine);

            pack.push_back(std::move(self));
            pack.push_back(std::move(cand));
            monster_update(data, level, pack[0], foes, game_rng, kNow, 0.04f, crowd, shots, pack);
            const bool walked_to_kin = pack[0].mode == "WL" && subtile_of(pack[0].unit.goal_x) == kCandX;
            assert(walked_to_kin == (row.want_found != 0));
        } else {
            assert(row.kind == 2 || row.kind == 3);
            const int self_row = row.kind == 3 ? kRadamentRow : kMummyRow;
            setup_mummy_type(fixture, self_row, row.kind == 3 ? "radament" : "unraveler1");

            auto& cand_type = fixture.monster(kOtherBaseRow, "skeleton1");
            cand_type.ai_name = "Skeleton";
            cand_type.can_walk = true;
            cand_type.low_undead = row.cand_undead == 1;
            cand_type.undead = row.cand_undead >= 1;

            Monster self = make_monster(data, self_row, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
            self.id = 1;
            self.aware = true;
            self.first_sight = true;
            self.align = row.searcher_align;

            Monster cand = make_monster(data, kOtherBaseRow, subtile_center(kCandX), subtile_center(kCandY), spawn, 0);
            cand.id = 2;
            cand.align = row.cand_align;
            if (row.cand_boss) cand.boss = d2d::rules::Boss::champion;
            apply_hp_and_mode(cand, row.cand_mode, row.cur_fine, row.max_fine);
            if (row.cand_spent) cand.corpse_used = true;

            pack.push_back(std::move(self));
            pack.push_back(std::move(cand));
            monster_update(data, level, pack[0], foes, game_rng, kNow, 0.04f, crowd, shots, pack);
            if (row.want_kind == 1) {
                assert(pack[0].skill == kRaiseSkill);
            } else if (row.want_kind == 2) {
                assert(pack[0].skill == kHealSkill);
            } else if (row.want_in_reach == 0) {
                // Not in_reach -> greater_mummy closes in at pace 50 (move_pct == 50, WL toward foe).
                assert(pack[0].skill == -1);
                assert(pack[0].mode == "WL" && pack[0].move_pct == 50);
            } else {
                // In reach but neither corpse nor hurt aid (e.g. full HP or DT) -> idles or circles.
                assert(pack[0].skill == -1);
                assert(!(pack[0].mode == "WL" && pack[0].move_pct == 50));
            }
        }
        ++checked;
    }
    assert(checked == std::ssize(kCases));

    // Shattered corpses must also be skipped before counting input.in_reach for GreaterMummy.
    {
        d2d::test::TestData fixture;
        init_mummy_data(fixture, kRowLimit);
        setup_mummy_type(fixture, kMummyRow, "unraveler1");

        auto& cand_type = fixture.monster(kOtherBaseRow, "skeleton1");
        cand_type.ai_name = "Skeleton";
        cand_type.can_walk = true;
        cand_type.low_undead = true;
        cand_type.undead = true;

        auto foes = make_foes(0);
        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        std::vector<Missile> shots;

        Monster self = make_monster(fixture.data, kMummyRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;

        Monster shattered = make_monster(fixture.data, kOtherBaseRow, subtile_center(kCandX), subtile_center(kCandY), spawn, 0);
        shattered.id = 2;
        shattered.hit_points = 0;
        shattered.mode = "DD";
        shattered.shatter = true;

        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        pack.push_back(std::move(shattered));
        monster_update(fixture.data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        assert(pack[0].skill == -1 && pack[0].mode == "WL" && pack[0].move_pct == 50);
    }

    test_gone_and_oob_skips(level, crowd);
    test_radament_mon_bin_variants(level, crowd);

    std::printf("test_act2_search: ok (%td cases)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_act2_search: %s\n", error.what());
    return 1;
}
