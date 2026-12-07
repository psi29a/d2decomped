// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock game.exe 1.14d FetishShaman corpse search (FUN_005f99a0):
// - Requires FUN_006259b0(other) == 0 (align == 0) rather than only align != 1.
// - Checks BaseId (0x8d, or 0x18c unless aip[1] == 1), own group when aip[1] == 0,
//   boss exclusion when aip[1] <= 2, usable corpse state, and reach aip[4].
// Zero-MPQ regression test using d2d::test::TestData.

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
#include <test_data.hpp>
#include <uniques.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <iterator>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct ShamanSearchCase {
    int any_group;
    int cand_base;
    int cand_align;
    int cand_boss;
    int cand_own_group;
    int cand_spent;
    int cand_dist;
    int want_found;
    const char* name;
};

constexpr ShamanSearchCase kCases[] = {
#include "../fetish_shaman_search_cases.inc"
};

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }

}   // namespace

int main() try {
    constexpr int kRaiseSkill = 228;
    constexpr int kShamanRow = 0x90;
    constexpr int kRowLimit = 0x1A0;
    constexpr int kMapTiles = 30;
    constexpr int kOriginX = 50;
    constexpr int kOriginY = 50;

    Level level;
    level.id = d2d::rules::level_ids::kFlayerJungle;
    level.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
    level.walk.assign(std::size_t(kMapTiles * 5 * kMapTiles * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });

    const Crowd crowd;
    std::ptrdiff_t checked = 0;

    for (const auto& row : kCases) {
        d2d::test::TestData fixture;
        auto& data = fixture.data;
        data.mon_bin.resize(kRowLimit);
        for (int idx = 0; idx < kRowLimit; ++idx) data.mon_bin[std::size_t(idx)] = std::size_t(idx);
        data.monsters.types.resize(kRowLimit);
        data.mon_npc.resize(kRowLimit);
        fixture.mon_level(1, 100, 10, 10, 10);

        auto& raise = fixture.skill(kRaiseSkill, "Resurrect");
        raise.srvdofunc = d2d::rules::ServerDoFunction(97);
        data.mon_seqs["seq_raise"] = { { "S1", 0, 1 } };

        auto& shaman_type = fixture.monster(kShamanRow, "fetishshaman1");
        shaman_type.ai_name = "FetishShaman";
        shaman_type.size = 2;
        shaman_type.can_walk = true;
        shaman_type.velocity = 4;
        shaman_type.skill[2] = "Resurrect";
        shaman_type.sk_mode[2] = "seq_raise";
        shaman_type.diff[0].aidist = 40;
        shaman_type.diff[0].aip = { 100, row.any_group, 200, 0, 10, 0, 0, 0 };

        auto& cand_type = fixture.monster(row.cand_base, "cand_fetish");
        cand_type.ai_name = "Fetish";
        cand_type.can_walk = true;

        std::array<Foe, 1> foes{};
        foes[0].x = subtile_center(kOriginX);
        foes[0].y = subtile_center(kOriginY - 20);
        foes[0].size = 2;
        foes[0].alive = true;
        foes[0].threat = 14;

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        std::vector<Missile> shots;

        Monster self = make_monster(data, kShamanRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;

        Monster cand = make_monster(data, row.cand_base, subtile_center(kOriginX + row.cand_dist), subtile_center(kOriginY), spawn, 0);
        cand.id = 2;
        cand.align = row.cand_align;
        cand.leader = row.cand_own_group ? 0 : 99;
        if (row.cand_boss) cand.boss = d2d::rules::Boss::champion;
        cand.hit_points = 0;
        cand.mode = "DD";
        if (row.cand_spent) cand.corpse_used = true;

        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        pack.push_back(std::move(cand));

        monster_update(data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        const bool raised = pack[0].skill == kRaiseSkill;
        assert(raised == (row.want_found != 0));
        ++checked;
    }
    assert(checked == std::ssize(kCases));

    std::printf("test_fetish_shaman_search: ok (%td cases)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_fetish_shaman_search: %s\n", error.what());
    return 1;
}
