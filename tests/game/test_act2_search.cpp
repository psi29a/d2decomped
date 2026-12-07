// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock game.exe 1.14d Act 2 unit searches:
// - Panther (FUN_005b0d00): matches BaseId rather than exact MonStats class.
// - SandRaider (FUN_005f06b0): requires align == 0 (FUN_006259b0).
// - GreaterMummy / Radament (FUN_005f2a00): checks friends() and align != 2,
//   skips spent/shattered corpses before counting in_reach, and skips
//   champions/uniques/superuniques for non-Radament mummies.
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
    int cand_hurt;
    int cand_undead;
    int want_found;
    int want_in_reach;
    int want_kind;
    const char* name;
};

constexpr Act2SearchCase kCases[] = {
#include "../act2_search_cases.inc"
};

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }
int subtile_of(float pos) { return int(std::floor(pos * 5.f)); }

}   // namespace

int main() try {
    constexpr int kRaiseSkill = 228;
    constexpr int kHealSkill = 229;

    constexpr int kPantherRow = 10;
    constexpr int kPantherAltRow = 11;
    constexpr int kOtherBaseRow = 12;
    constexpr int kRaiderRow = 20;
    constexpr int kMummyRow = 30;
    constexpr int kRadamentRow = d2d::rules::monster_ids::kRadament;
    constexpr int kRowLimit = kRadamentRow + 16;

    constexpr int kMapTiles = 30;
    constexpr int kOriginX = 50;
    constexpr int kOriginY = 50;
    constexpr int kCandX = 65;   // 15 subtiles east (squared 225 <= 25^2, > aip3^2=25)
    constexpr int kCandY = 50;

    Level level;
    level.id = d2d::rules::level_ids::kRockyWaste;
    level.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
    level.walk.assign(std::size_t(kMapTiles * 5 * kMapTiles * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });

    const Crowd crowd;
    std::ptrdiff_t checked = 0;

    for (const auto& row : kCases) {
        d2d::test::TestData fixture;
        auto& data = fixture.data;
        data.mon_bin.resize(kRowLimit);
        for (int i = 0; i < kRowLimit; ++i) data.mon_bin[std::size_t(i)] = std::size_t(i);
        data.monsters.types.resize(kRowLimit);
        data.mon_npc.resize(kRowLimit);
        fixture.mon_level(1, 100, 10, 10, 10);

        auto& raise_skill = fixture.skill(kRaiseSkill, "Resurrect2");
        raise_skill.srvdofunc = d2d::rules::ServerDoFunction(97);
        data.mon_seqs["S1"] = { { "S1", 0, 1 } };

        auto& heal_skill = fixture.skill(kHealSkill, "Bestow");
        heal_skill.srvdofunc = d2d::rules::ServerDoFunction::kBestow;

        std::array<Foe, 1> foes{};
        foes[0].x = subtile_center(kOriginX);
        foes[0].y = subtile_center(kOriginY - 10);
        foes[0].size = 2;
        foes[0].alive = true;
        foes[0].threat = 14;
        foes[0].hostile = row.searcher_align == 2;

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
            if (row.cand_mode == 12) {
                cand.hit_points = 0;
                cand.mode = "DD";
            }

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
            self.stats.hit_points = 100;
            self.hit_points = 50;

            Monster cand = make_monster(data, kOtherBaseRow, subtile_center(kCandX), subtile_center(kCandY), spawn, 0);
            cand.id = 2;
            cand.align = row.cand_align;

            pack.push_back(std::move(self));
            pack.push_back(std::move(cand));
            monster_update(data, level, pack[0], foes, game_rng, kNow, 0.04f, crowd, shots, pack);
            const bool walked_to_kin = pack[0].mode == "WL" && subtile_of(pack[0].unit.goal_x) == kCandX;
            assert(walked_to_kin == (row.want_found != 0));
        } else {
            assert(row.kind == 2 || row.kind == 3);
            const int self_row = row.kind == 3 ? kRadamentRow : kMummyRow;
            auto& mummy_type = fixture.monster(self_row, row.kind == 3 ? "radament" : "unraveler1");
            mummy_type.ai_name = "GreaterMummy";
            mummy_type.size = 2;
            mummy_type.can_walk = true;
            mummy_type.velocity = 4;
            mummy_type.skill[0] = "Resurrect2";
            mummy_type.sk_mode[0] = "S1";
            mummy_type.skill[1] = "Bestow";
            mummy_type.sk_mode[1] = "S1";
            mummy_type.diff[0].aidist = 40;
            mummy_type.diff[0].aip = { 0, 100, 100, 0, 25, 0, 0, 0 };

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
            cand.stats.hit_points = 100;
            cand.hit_points = row.cand_hurt ? 50 : 100;
            if (row.cand_boss) cand.boss = d2d::rules::Boss::champion;
            if (row.cand_mode == 12) {
                cand.hit_points = 0;
                cand.mode = "DD";
            }
            if (row.cand_spent) cand.corpse_used = true;

            pack.push_back(std::move(self));
            pack.push_back(std::move(cand));
            monster_update(data, level, pack[0], foes, game_rng, kNow, 0.04f, crowd, shots, pack);
            if (row.want_kind == 1) {
                assert(pack[0].skill == kRaiseSkill);
            } else if (row.want_kind == 2) {
                assert(pack[0].skill == kHealSkill);
            } else {
                // Not in_reach -> greater_mummy closes in at pace 50 (move_pct == 50, WL toward foe).
                assert(row.want_in_reach == 0);
                assert(pack[0].skill == -1);
                assert(pack[0].mode == "WL" && pack[0].move_pct == 50);
            }
        }
        ++checked;
    }
    assert(checked == std::ssize(kCases));

    // Shattered corpses must also be skipped before counting input.in_reach for GreaterMummy.
    {
        d2d::test::TestData fixture;
        auto& data = fixture.data;
        data.mon_bin.resize(kRowLimit);
        for (int i = 0; i < kRowLimit; ++i) data.mon_bin[std::size_t(i)] = std::size_t(i);
        data.monsters.types.resize(kRowLimit);
        data.mon_npc.resize(kRowLimit);
        fixture.mon_level(1, 100, 10, 10, 10);
        auto& raise_skill = fixture.skill(kRaiseSkill, "Resurrect2");
        raise_skill.srvdofunc = d2d::rules::ServerDoFunction(97);
        data.mon_seqs["S1"] = { { "S1", 0, 1 } };

        auto& mummy_type = fixture.monster(kMummyRow, "unraveler1");
        mummy_type.ai_name = "GreaterMummy";
        mummy_type.size = 2;
        mummy_type.can_walk = true;
        mummy_type.velocity = 4;
        mummy_type.skill[0] = "Resurrect2";
        mummy_type.sk_mode[0] = "S1";
        mummy_type.diff[0].aidist = 40;
        mummy_type.diff[0].aip = { 0, 100, 0, 0, 25, 0, 0, 0 };

        auto& cand_type = fixture.monster(kOtherBaseRow, "skeleton1");
        cand_type.ai_name = "Skeleton";
        cand_type.can_walk = true;
        cand_type.low_undead = true;
        cand_type.undead = true;

        std::array<Foe, 1> foes{};
        foes[0].x = subtile_center(kOriginX);
        foes[0].y = subtile_center(kOriginY - 10);
        foes[0].size = 2;
        foes[0].alive = true;
        foes[0].threat = 14;

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        std::vector<Missile> shots;

        Monster self = make_monster(data, kMummyRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;

        Monster shattered = make_monster(data, kOtherBaseRow, subtile_center(kCandX), subtile_center(kCandY), spawn, 0);
        shattered.id = 2;
        shattered.hit_points = 0;
        shattered.mode = "DD";
        shattered.shatter = true;

        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        pack.push_back(std::move(shattered));
        monster_update(data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        assert(pack[0].skill == -1 && pack[0].mode == "WL" && pack[0].move_pct == 50);
    }

    std::printf("test_act2_search: ok (%td cases)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_act2_search: %s\n", error.what());
    return 1;
}
