// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock game.exe 1.14d LAB_005a77d0 (Fight::knock_back & Fight::struck_event):
// - Bounds-checks target.type against monsters.types (FUN_0046c140).
// - Skips knockback path/mode setup in DT mode (0x5a7814).
// - Resolves mon_bin[0x4e] sandleaper1 BaseId for 10-subtile knockback vs 5.
// - Guards level == nullptr in collision callback.
// Zero-MPQ regression test using d2d::test::TestData.

#include <ai.hpp>
#include <ai/units.hpp>
#include <cues.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <loot.hpp>
#include <monsters.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <test_data.hpp>

#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <iterator>
#include <string_view>

using namespace d2d::game;

namespace {

struct KnockbackCase {
    int class_kind;
    int has_gh;
    int has_kb;
    int mode;
    int want_ret;
    int want_applied;
    int want_dist;
    const char* name;
};

constexpr KnockbackCase kCases[] = {
#include "../monster_knockback_cases.inc"
};

constexpr int kNormalRow = 0x10;
constexpr int kLeaperRow = 0x4e;
constexpr int kLeaperVarRow = 0x60;
constexpr int kOobRow = 0x120;
constexpr int kRowLimit = 0x100;
constexpr int kMapTiles = 30;
constexpr int kTargetX = 50;
constexpr int kTargetY = 50;
constexpr int kFromX = 45;
constexpr int kFromY = 50;

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }
int subtile_of(float pos) { return int(std::floor(pos * 5.f)); }

std::string_view mode_name(int mode_id) {
    if (mode_id == 0) return "DT";
    if (mode_id == 2) return "WL";
    if (mode_id == 3) return "GH";
    if (mode_id == 12) return "DD";
    return "NU";
}

void init_knockback_fixture(d2d::test::TestData& fixture, bool has_gh, bool has_kb) {
    auto& data = fixture.data;
    data.mon_bin.resize(kRowLimit);
    for (int idx = 0; idx < kRowLimit; ++idx) data.mon_bin[std::size_t(idx)] = std::size_t(idx);
    data.monsters.types.resize(kRowLimit);
    data.mon_npc.resize(kRowLimit);
    fixture.mon_level(1, 100, 10, 10, 10);

    auto configure = [&](int row, const char* id, int base) {
        auto& info = fixture.monster(row, id, base);
        info.can_get_hit = has_gh;
        info.can_knock_back = has_kb;
        info.can_walk = true;
    };
    configure(kNormalRow, "zombie1", kNormalRow);
    configure(kLeaperRow, "sandleaper1", kLeaperRow);
    configure(kLeaperVarRow, "sandleaper2", kLeaperRow);
}

}   // namespace

int main() try {
    Level level;
    level.id = d2d::rules::level_ids::kRockyWaste;
    level.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
    level.walk.assign(std::size_t(kMapTiles * 5 * kMapTiles * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });

    std::ptrdiff_t checked = 0;

    for (const auto& row : kCases) {
        d2d::test::TestData fixture;
        init_knockback_fixture(fixture, row.has_gh != 0, row.has_kb != 0);
        auto& data = fixture.data;

        const int make_row = row.class_kind == 1 ? kLeaperRow
                           : row.class_kind == 2 ? kLeaperVarRow
                                                 : kNormalRow;
        const int type_id = row.class_kind == 3 ? -1
                          : row.class_kind == 4 ? kOobRow
                                                : make_row;

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng fight_rng{ 7 };
        Monster target = make_monster(data, make_row, subtile_center(kTargetX), subtile_center(kTargetY), spawn, 0);
        target.id = 2;
        target.type = type_id;
        const std::string_view initial_mode = mode_name(row.mode);
        target.mode = initial_mode;

        Cues cues;
        cues.game_data = &data;
        Loot loot{ &data, &level, fight_rng, cues };
        Fight fight{ &data, &level, fight_rng, loot, cues };
        fight.knock_back(target, subtile_center(kFromX), subtile_center(kFromY), 1000);

        const bool applied = target.mode == "KB";
        assert(applied == (row.want_applied != 0));
        if (row.want_applied != 0) {
            const auto expected_end = d2d::rules::knockback_point(kTargetX, kTargetY, kFromX, kFromY, row.want_dist);
            const int got_end_x = subtile_of(target.leap_to_x);
            const int got_end_y = subtile_of(target.leap_to_y);
            assert(got_end_x == expected_end.first && got_end_y == expected_end.second);
        } else {
            assert(target.mode == initial_mode && target.leap_to_x == 0.f && target.leap_to_y == 0.f);
        }
        ++checked;
    }
    assert(checked == std::ssize(kCases));

    // Additional regressions: OOB struck_event, shifted/short/empty mon_bin, and nullptr level.
    auto run_knock = [&](int cand_type, Level* opt_level, auto&& setup_data) {
        d2d::test::TestData fixture;
        init_knockback_fixture(fixture, true, true);
        setup_data(fixture.data);

        const int make_row = (cand_type >= 0 && std::size_t(cand_type) < fixture.data.monsters.types.size()) ? cand_type : kNormalRow;
        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng fight_rng{ 7 };
        Monster target = make_monster(fixture.data, make_row, subtile_center(kTargetX), subtile_center(kTargetY), spawn, 0);
        target.id = 2;
        target.type = cand_type;

        Cues cues;
        cues.game_data = &fixture.data;
        Loot loot{ &fixture.data, opt_level, fight_rng, cues };
        Fight fight{ &fixture.data, opt_level, fight_rng, loot, cues };
        fight.knock_back(target, subtile_center(kFromX), subtile_center(kFromY), 1000);
        return target.mode == "KB" ? subtile_of(target.leap_to_x) - kTargetX : -1;
    };

    // Shifted mon_bin: 0x4e -> 90; row 90 (base 90) gets 10-subtile knockback (+6), row 0x4e gets 5-subtile (+3).
    auto setup_shifted = [](GameData& data) {
        data.mon_bin[kLeaperRow] = 90;
        data.monsters.types[90] = data.monsters.types[kLeaperRow];
        data.monsters.types[90].base = 90;
    };
    const int shifted_leaper_dx = run_knock(90, &level, setup_shifted);
    const int shifted_old_row_dx = run_knock(kLeaperRow, &level, setup_shifted);
    assert(shifted_leaper_dx == 6 && shifted_old_row_dx == 3);

    // Short mon_bin returns -1; raw base == -1 must NOT match -1 == -1.
    auto setup_short = [](GameData& data) {
        data.mon_bin.resize(0x20);
        data.monsters.types[kNormalRow].base = -1;
    };
    const int short_neg_base_dx = run_knock(kNormalRow, &level, setup_short);
    assert(short_neg_base_dx == 3);

    // Empty mon_bin falls back to 0x4e directly.
    const int empty_bin_leaper_dx = run_knock(kLeaperRow, &level, [](GameData& data) { data.mon_bin.clear(); });
    assert(empty_bin_leaper_dx == 6);

    // nullptr level safely computes unobstructed knockback without dereferencing level.
    const int null_level_dx = run_knock(kNormalRow, nullptr, [](GameData&) {});
    assert(null_level_dx == 3);

    // struck_event bounds-checks negative and past-end target.type without crashing.
    {
        d2d::test::TestData fixture;
        init_knockback_fixture(fixture, true, true);
        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng fight_rng{ 7 };
        Cues cues;
        cues.game_data = &fixture.data;
        Loot loot{ &fixture.data, &level, fight_rng, cues };
        Fight fight{ &fixture.data, &level, fight_rng, loot, cues };

        Monster neg_unit = make_monster(fixture.data, kNormalRow, subtile_center(kTargetX), subtile_center(kTargetY), spawn, 0);
        neg_unit.type = -1;
        neg_unit.hit_points = 10;
        fight.struck_event(neg_unit, true);
        const bool neg_triggered = neg_unit.struck_event;

        Monster oob_unit = make_monster(fixture.data, kNormalRow, subtile_center(kTargetX), subtile_center(kTargetY), spawn, 0);
        oob_unit.type = kOobRow;
        oob_unit.hit_points = 10;
        fight.struck_event(oob_unit, true);
        const bool oob_triggered = oob_unit.struck_event;

        Monster normal_unit = make_monster(fixture.data, kNormalRow, subtile_center(kTargetX), subtile_center(kTargetY), spawn, 0);
        normal_unit.hit_points = 10;
        fight.struck_event(normal_unit, true);
        const bool normal_suppressed = !normal_unit.struck_event;

        assert(neg_triggered && oob_triggered && normal_suppressed);
    }

    std::printf("test_monster_knockback: ok (%td cases)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monster_knockback: %s\n", error.what());
    return 1;
}
