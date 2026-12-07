// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock game.exe 1.14d Act 4 unit searches:
// - Regurgitator (FUN_005fa690): requires align == 0 (FUN_006259b0) on usable corpses.
// - OblivionKnight (FUN_005fae40): checks BaseId == 0x136 (doomknight1), friends(),
//   and align == 0 within 50 subtiles (squared 2500), in near_order.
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
#include <test_data.hpp>

#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <iterator>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct Act4SearchCase {
    int kind;
    int searcher_align;
    int cand_same_base;
    int cand_align;
    int cand_mode;
    int cand_spent;
    int cand_flag200;
    int cand_dist;
    int want_found;
    const char* name;
};

constexpr Act4SearchCase kCases[] = {
#include "../act4_search_cases.inc"
};

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }
int subtile_of(float pos) { return int(std::floor(pos * 5.f)); }

}   // namespace

int main() try {
    constexpr int kRegurgRow = 0x135;
    constexpr int kKnightBaseRow = 0x136;
    constexpr int kOblivRow = 0x138;
    constexpr int kKnightVariantRow = 0x140;
    constexpr int kRowLimit = 0x150;
    constexpr int kMapTiles = 30;
    constexpr int kOriginX = 50;
    constexpr int kOriginY = 50;

    Level level;
    level.id = d2d::rules::level_ids::kChaosSanctuary;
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

        if (row.kind == 0) {
            auto& regurg_type = fixture.monster(kRegurgRow, "regurgitator1");
            regurg_type.ai_name = "Regurgitator";
            regurg_type.size = 2;
            regurg_type.can_walk = true;
            regurg_type.velocity = 4;
            regurg_type.diff[0].aidist = 40;
            regurg_type.diff[0].aip = { 0, 0, 0, 0, 100, 15, 0, 0 };

            auto& corp_type = fixture.monster(kKnightVariantRow, "doomknight_corp");
            corp_type.ai_name = "DoomKnight";
            corp_type.can_walk = true;

            Monster self = make_monster(data, kRegurgRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
            self.id = 1;
            self.aware = true;
            self.first_sight = true;
            self.align = row.searcher_align;

            const int cand_x = kOriginX + row.cand_dist;
            Monster cand = make_monster(data, kKnightVariantRow, subtile_center(cand_x), subtile_center(kOriginY), spawn, 0);
            cand.id = 2;
            cand.align = row.cand_align;
            cand.hit_points = 0;
            cand.mode = "DD";
            cand.corpse_used = row.cand_spent != 0;
            cand.shatter = row.cand_flag200 != 0;

            std::vector<Monster> pack;
            pack.push_back(std::move(self));
            pack.push_back(std::move(cand));

            monster_update(data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
            const bool found = pack[0].ai_state == 2 && pack[0].ai_state2 == 2 && pack[0].mode == "WL"
                            && subtile_of(pack[0].unit.goal_x) == cand_x;
            assert(found == (row.want_found != 0));
        } else {
            assert(row.kind == 1);
            auto& obliv_type = fixture.monster(kOblivRow, "doomknight3");
            obliv_type.ai_name = "OblivionKnight";
            obliv_type.size = 2;
            obliv_type.can_walk = true;
            obliv_type.velocity = 4;
            obliv_type.diff[0].aidist = 40;
            obliv_type.diff[0].aip = { 40, 0, 0, 0, 0, 0, 0, 0 };

            fixture.monster(kKnightBaseRow, "doomknight1").can_walk = true;
            fixture.monster(kKnightVariantRow, "doomknight_var", kKnightBaseRow).can_walk = true;

            const int cand_row = row.cand_same_base ? kKnightVariantRow : kOblivRow;
            Monster self = make_monster(data, kOblivRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
            self.id = 1;
            self.aware = true;
            self.first_sight = true;
            self.align = row.searcher_align;

            const int cand_x = kOriginX + row.cand_dist;
            Monster cand = make_monster(data, cand_row, subtile_center(cand_x), subtile_center(kOriginY), spawn, 0);
            cand.id = 2;
            cand.align = row.cand_align;

            std::vector<Monster> pack;
            pack.push_back(std::move(self));
            pack.push_back(std::move(cand));

            monster_update(data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
            const bool walked_to_knight = pack[0].mode == "WL" && subtile_of(pack[0].unit.goal_x) == cand_x;
            assert(walked_to_knight == (row.want_found != 0));
        }
        ++checked;
    }
    assert(checked == std::ssize(kCases));

    std::printf("test_act4_search: ok (%td cases)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_act4_search: %s\n", error.what());
    return 1;
}
