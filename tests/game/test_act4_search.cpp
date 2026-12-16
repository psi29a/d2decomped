// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock game.exe 1.14d Act 4 unit searches:
// - Regurgitator (FUN_005fa690): requires align == 0 (FUN_006259b0), DT/DD corpse
//   mode (FUN_0063ea40), and MonStats2.soft (FUN_004638a0 bit 0xc).
// - OblivionKnight (FUN_005fae40): checks bounds-checked mon_bin[0x136] BaseId,
//   !DT/!DD mode-only liveness (FUN_0063ea40), friends(), and align == 0 within 50 subtiles.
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
    int cand_soft;
    int cur_fine;
    int cand_dist;
    int want_found;
    const char* name;
};

constexpr Act4SearchCase kCases[] = {
#include "../act4_search_cases.inc"
};

constexpr int kRegurgRow = 0x135;
constexpr int kKnightBaseRow = 0x136;
constexpr int kOblivRow = 0x138;
constexpr int kKnightVariantRow = 0x140;
constexpr int kRowLimit = 0x160;
constexpr int kMapTiles = 30;
constexpr int kOriginX = 50;
constexpr int kOriginY = 50;

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }
int subtile_of(float pos) { return int(std::floor(pos * 5.f)); }

void apply_hp_and_mode(Monster& unit, int mode_id, int cur_fine) {
    unit.stats.hit_points = 100;
    unit.max_life_frac = 0;
    unit.set_life_fine(cur_fine);
    unit.mode = mode_id == 0 ? "DT" : mode_id == 12 ? "DD" : "NU";
}

Level make_level() {
    Level level;
    level.id = d2d::rules::level_ids::kChaosSanctuary;
    level.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
    level.walk.assign(std::size_t(kMapTiles * 5 * kMapTiles * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });
    return level;
}

void init_data(d2d::test::TestData& fixture, int row_limit) {
    auto& data = fixture.data;
    data.mon_bin.resize(std::size_t(row_limit));
    for (int idx = 0; idx < row_limit; ++idx) data.mon_bin[std::size_t(idx)] = std::size_t(idx);
    data.monsters.types.resize(std::size_t(row_limit));
    data.mon_npc.resize(std::size_t(row_limit));
    fixture.mon_level(1, 100, 10, 10, 10);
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

void setup_regurg(d2d::test::TestData& fixture, int cand_row, bool soft) {
    auto& regurg_type = fixture.monster(kRegurgRow, "regurgitator1");
    regurg_type.ai_name = "Regurgitator";
    regurg_type.size = 2;
    regurg_type.can_walk = true;
    regurg_type.velocity = 4;
    regurg_type.diff[0].aidist = 40;
    regurg_type.diff[0].aip = { 0, 0, 0, 0, 100, 15, 0, 0 };

    auto& corp_type = fixture.monster(cand_row, "doomknight_corp");
    corp_type.ai_name = "DoomKnight";
    corp_type.can_walk = true;
    corp_type.soft = soft;
}

void setup_obliv(d2d::test::TestData& fixture, int knight_base_row, int variant_row) {
    auto& obliv_type = fixture.monster(kOblivRow, "doomknight3");
    obliv_type.ai_name = "OblivionKnight";
    obliv_type.size = 2;
    obliv_type.can_walk = true;
    obliv_type.velocity = 4;
    obliv_type.diff[0].aidist = 40;
    obliv_type.diff[0].aip = { 40, 0, 0, 0, 0, 0, 0, 0 };

    fixture.monster(knight_base_row, "doomknight1").can_walk = true;
    fixture.monster(variant_row, "doomknight_var", knight_base_row).can_walk = true;
}

void test_gone_and_oob_skips(const Level& level, const Crowd& crowd) {
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng game_rng{ 7 };
    std::vector<Missile> shots;
    auto foes = make_foes(0);

    // Regurgitator skips gone=true and OOB other.type, and resets ai_state==2 when tracked target is gone.
    {
        d2d::test::TestData fixture;
        init_data(fixture, kRowLimit);
        setup_regurg(fixture, kKnightVariantRow, true);

        Monster self = make_monster(fixture.data, kRegurgRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;

        Monster gone_corpse = make_monster(fixture.data, kKnightVariantRow, subtile_center(kOriginX + 10), subtile_center(kOriginY), spawn, 0);
        gone_corpse.id = 2;
        gone_corpse.gone = true;
        apply_hp_and_mode(gone_corpse, 12, 0);

        Monster oob_neg = make_monster(fixture.data, kKnightVariantRow, subtile_center(kOriginX + 10), subtile_center(kOriginY), spawn, 0);
        oob_neg.id = 3;
        oob_neg.type = -1;
        apply_hp_and_mode(oob_neg, 12, 0);

        Monster oob_high = make_monster(fixture.data, kKnightVariantRow, subtile_center(kOriginX + 10), subtile_center(kOriginY), spawn, 0);
        oob_high.id = 4;
        oob_high.type = kRowLimit + 10;
        apply_hp_and_mode(oob_high, 12, 0);

        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        pack.push_back(std::move(gone_corpse));
        pack.push_back(std::move(oob_neg));
        pack.push_back(std::move(oob_high));
        monster_update(fixture.data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        const bool picked_invalid = pack[0].ai_state == 2;
        assert(!picked_invalid);
    }

    {
        d2d::test::TestData fixture;
        init_data(fixture, kRowLimit);
        setup_regurg(fixture, kKnightVariantRow, true);

        Monster self = make_monster(fixture.data, kRegurgRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;
        self.ai_state = 2;
        self.ai_state2 = 2;

        Monster tracked_gone = make_monster(fixture.data, kKnightVariantRow, subtile_center(kOriginX + 1), subtile_center(kOriginY), spawn, 0);
        tracked_gone.id = 2;
        tracked_gone.gone = true;
        apply_hp_and_mode(tracked_gone, 12, 0);

        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        pack.push_back(std::move(tracked_gone));
        monster_update(fixture.data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        const int state_after = pack[0].ai_state;
        assert(state_after == 0);
    }

    // OblivionKnight skips gone=true and OOB other.type.
    {
        d2d::test::TestData fixture;
        init_data(fixture, kRowLimit);
        setup_obliv(fixture, kKnightBaseRow, kKnightVariantRow);

        Monster self = make_monster(fixture.data, kOblivRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;

        Monster gone_knight = make_monster(fixture.data, kKnightVariantRow, subtile_center(kOriginX + 15), subtile_center(kOriginY), spawn, 0);
        gone_knight.id = 2;
        gone_knight.gone = true;

        Monster oob_neg = make_monster(fixture.data, kKnightVariantRow, subtile_center(kOriginX + 15), subtile_center(kOriginY), spawn, 0);
        oob_neg.id = 3;
        oob_neg.type = -1;

        Monster oob_high = make_monster(fixture.data, kKnightVariantRow, subtile_center(kOriginX + 15), subtile_center(kOriginY), spawn, 0);
        oob_high.id = 4;
        oob_high.type = kRowLimit + 10;

        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        pack.push_back(std::move(gone_knight));
        pack.push_back(std::move(oob_neg));
        pack.push_back(std::move(oob_high));
        monster_update(fixture.data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        const bool walked_to_knight = pack[0].mode == "WL" && subtile_of(pack[0].unit.goal_x) == kOriginX + 15;
        assert(!walked_to_knight);
    }
}

void test_oblivion_mon_bin_variants(const Level& level, const Crowd& crowd) {
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng game_rng{ 7 };
    std::vector<Missile> shots;
    auto foes = make_foes(0);

    auto run_with = [&](auto configure) {
        d2d::test::TestData fixture;
        init_data(fixture, kRowLimit);
        constexpr int kShiftedKnightBase = kKnightVariantRow + 8;
        configure(fixture, kShiftedKnightBase);

        Monster self = make_monster(fixture.data, kOblivRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;

        const int cand_x = kOriginX + 15;
        Monster cand = make_monster(fixture.data, kKnightVariantRow, subtile_center(cand_x), subtile_center(kOriginY), spawn, 0);
        cand.id = 2;

        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        pack.push_back(std::move(cand));
        monster_update(fixture.data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        return pack[0].mode == "WL" && subtile_of(pack[0].unit.goal_x) == cand_x;
    };

    const bool shifted_hit = run_with([](d2d::test::TestData& fixture, int shifted_base) {
        fixture.data.mon_bin[std::size_t(kKnightBaseRow)] = std::size_t(shifted_base);
        setup_obliv(fixture, shifted_base, kKnightVariantRow);
    });
    const bool short_bin_miss = run_with([](d2d::test::TestData& fixture, int) {
        fixture.data.mon_bin.resize(kKnightBaseRow);
        setup_obliv(fixture, kKnightBaseRow, kKnightVariantRow);
    });
    const bool empty_bin_hit = run_with([](d2d::test::TestData& fixture, int) {
        fixture.data.mon_bin.clear();
        setup_obliv(fixture, kKnightBaseRow, kKnightVariantRow);
    });

    assert(shifted_hit);
    assert(!short_bin_miss);
    assert(empty_bin_hit);
}

}   // namespace

int main() try {
    const Level level = make_level();
    const Crowd crowd;
    std::ptrdiff_t checked = 0;

    for (const auto& row : kCases) {
        d2d::test::TestData fixture;
        init_data(fixture, kRowLimit);
        auto& data = fixture.data;
        auto foes = make_foes(row.searcher_align);

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        std::vector<Missile> shots;

        if (row.kind == 0) {
            setup_regurg(fixture, kKnightVariantRow, row.cand_soft != 0);

            Monster self = make_monster(data, kRegurgRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
            self.id = 1;
            self.aware = true;
            self.first_sight = true;
            self.align = row.searcher_align;

            const int cand_x = kOriginX + row.cand_dist;
            Monster cand = make_monster(data, kKnightVariantRow, subtile_center(cand_x), subtile_center(kOriginY), spawn, 0);
            cand.id = 2;
            cand.align = row.cand_align;
            apply_hp_and_mode(cand, row.cand_mode, row.cur_fine);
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
            setup_obliv(fixture, kKnightBaseRow, kKnightVariantRow);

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
            apply_hp_and_mode(cand, row.cand_mode, row.cur_fine);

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

    test_gone_and_oob_skips(level, crowd);
    test_oblivion_mon_bin_variants(level, crowd);

    std::printf("test_act4_search: ok (%td cases)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_act4_search: %s\n", error.what());
    return 1;
}
