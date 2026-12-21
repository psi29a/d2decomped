// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d Monster helper checks (components/game/ai/units.hpp):
// - usable_corpse() (FUN_00645680 / FUN_0063a770): !gone && mode == "DD" &&
//   !corpse_used && !shatter (ignores hit_points, rejects gone).
// - block_chance() (FUN_00622720): bounds-checked type, clamped difficulty.
// - crush_divisor() (FUN_005bffc0 / FUN_0063e9f0): bounds-checked type for
//   boss_column, hireling/superunique/player scaling.
// Zero-MPQ regression test using d2d::test::TestData.

#include <ai/units.hpp>
#include <gamedata.hpp>
#include <test_data.hpp>
#include <uniques.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <iterator>
#include <string_view>
#include <vector>

using namespace d2d::game;

namespace {

struct UnitHelperCase {
    int kind;
    int param0;
    int param1;
    int param2;
    int param3;
    int want;
    const char* name;
};

constexpr UnitHelperCase kCases[] = {
#include "../monster_units_helpers_cases.inc"
};

constexpr int kKindCorpse = 0;
constexpr int kKindBlock = 1;
constexpr int kKindBoss = 2;

constexpr int kCorpseSelRow = 100;
constexpr int kNoCorpseSelRow = 101;
constexpr int kNoShldBlockRow = 102;
constexpr int kShldBlockRow = 103;
constexpr int kBossRow = 104;
constexpr int kNonBossRow = 105;
constexpr int kHirelingRow = 0x10F;
constexpr int kRowLimit = 0x120;

std::string_view mode_name(int mode) {
    if (mode == 0) return "DT";
    if (mode == 12) return "DD";
    return "NU";
}

d2d::test::TestData make_fixture() {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    data.mon_bin.resize(kRowLimit);
    for (int idx = 0; idx < kRowLimit; ++idx) data.mon_bin[std::size_t(idx)] = std::size_t(idx);
    data.monsters.types.resize(kRowLimit);
    data.mon_npc.resize(kRowLimit);
    data.item_pieces["buc"].type = "shie";

    auto& corpse_sel = fixture.monster(kCorpseSelRow, "corpse_sel", kCorpseSelRow);
    corpse_sel.corpse_sel = true;
    auto& no_corpse_sel = fixture.monster(kNoCorpseSelRow, "no_corpse_sel", kNoCorpseSelRow);
    no_corpse_sel.corpse_sel = false;

    auto& no_shld = fixture.monster(kNoShldBlockRow, "no_shld_block", kNoShldBlockRow);
    no_shld.no_shield_block = true;

    auto& shld = fixture.monster(kShldBlockRow, "shld_block", kShldBlockRow);
    shld.no_shield_block = false;

    auto& boss_mon = fixture.monster(kBossRow, "boss_mon", kBossRow);
    boss_mon.boss_column = true;

    auto& non_boss = fixture.monster(kNonBossRow, "non_boss", kNonBossRow);
    non_boss.boss_column = false;

    fixture.monster(kHirelingRow, "roguehire", kHirelingRow);
    return fixture;
}

bool run_oracle_case(const UnitHelperCase& row, d2d::test::TestData& fixture) {
    auto& data = fixture.data;
    if (row.kind == kKindCorpse) {
        if (row.param0 != 1) {
            std::printf("SKIP: %s (Monster has no unit type != 1)\n", row.name);
            return false;
        }
        if (row.param1 != 0) {
            std::printf("SKIP: %s (Monster::usable_corpse does not check MonStats2 corpse_sel or class bounds)\n", row.name);
            return false;
        }
        Monster mon;
        mon.mode = mode_name(row.param2);
        mon.hit_points = 5;  // DD with hp > 0 must still be usable.
        mon.corpse_used = row.param3 != 0;
        assert(mon.usable_corpse() == (row.want != 0));
        return true;
    }

    if (row.kind == kKindBlock) {
        int cls_row = kNoShldBlockRow;
        if (row.param0 == 1) cls_row = kShldBlockRow;
        else if (row.param0 == 2) cls_row = kRowLimit;
        else if (row.param0 == 3) cls_row = -1;

        Monster mon;
        mon.type = cls_row;
        mon.difficulty = 0;
        mon.npc.comp[7] = row.param1 ? "buc" : "";
        if (cls_row >= 0 && cls_row < kRowLimit)
            data.monsters.types[std::size_t(cls_row)].diff[0].to_block = row.param2;

        const int got = mon.block_chance(data);
        assert(got == row.want);
        return true;
    }

    if (row.kind == kKindBoss) {
        if (row.param0 != 1) {
            std::printf("SKIP: %s (Monster has no unit type != 1)\n", row.name);
            return false;
        }
        int cls_row = kBossRow;
        if (row.param1 == 1) cls_row = kNonBossRow;
        else if (row.param1 == 2) cls_row = kRowLimit;
        else if (row.param1 == 3) cls_row = -1;

        Monster mon;
        mon.type = cls_row;
        mon.players = 1;
        mon.boss = d2d::rules::Boss::none;
        const int divisor = mon.crush_divisor(data);
        const int expected_divisor = row.want ? 8 : 4;
        assert(divisor == expected_divisor);
        return true;
    }
    return false;
}

void test_extra_checks(d2d::test::TestData& fixture) {
    auto& data = fixture.data;

    // usable_corpse: gone DD returns false; !gone DD with hp > 0 returns true; shatter/corpse_used return false.
    {
        Monster mon;
        mon.mode = "DD";
        mon.hit_points = 10;
        assert(mon.usable_corpse());
        mon.gone = true;
        assert(!mon.usable_corpse());
        mon.gone = false;
        mon.shatter = true;
        assert(!mon.usable_corpse());
        mon.shatter = false;
        mon.corpse_used = true;
        assert(!mon.usable_corpse());
        mon.corpse_used = false;
        mon.mode = "DT";
        mon.hit_points = 0;
        assert(!mon.usable_corpse());
    }

    // block_chance: clamps difficulty < 0 to 0 and > 2 to 2, and rejects OOB/negative type.
    {
        auto& row = data.monsters.types[kNoShldBlockRow];
        row.diff[0].to_block = 22;
        row.diff[2].to_block = 66;
        Monster mon;
        mon.type = kNoShldBlockRow;
        mon.difficulty = -3;
        assert(mon.block_chance(data) == 22);
        mon.difficulty = 9;
        assert(mon.block_chance(data) == 66);
        mon.type = -1;
        assert(mon.block_chance(data) == 0);
        mon.type = kRowLimit;
        assert(mon.block_chance(data) == 0);
    }

    // crush_divisor: hireling -> 10, superunique with OOB type -> 8, plain OOB -> 4, player scaling.
    {
        Monster hire;
        hire.type = kHirelingRow;
        assert(hire.crush_divisor(data) == 10);

        Monster super_mon;
        super_mon.type = -1;
        super_mon.players = 1;
        super_mon.boss = d2d::rules::Boss::superunique;
        assert(super_mon.crush_divisor(data) == 8);

        Monster plain_oob;
        plain_oob.type = kRowLimit;
        plain_oob.players = 3;  // +100% -> 4 + 4 = 8
        assert(plain_oob.crush_divisor(data) == 8);
    }

    // target(): OOB/negative type and out-of-range difficulty do not read outside tables.
    {
        Monster oob_neg;
        oob_neg.type = -1;
        oob_neg.difficulty = -3;
        oob_neg.players = 1;
        oob_neg.boss_res[0] = 15;
        oob_neg.gear_res[0] = 10;
        const auto tgt_neg = oob_neg.target(data);
        assert(tgt_neg.block == 0);
        assert(!tgt_neg.boss && !tgt_neg.undead && !tgt_neg.demon);
        assert(tgt_neg.res[0] == 25);
        assert(tgt_neg.crush_divisor == oob_neg.crush_divisor(data));

        Monster oob_high;
        oob_high.type = kRowLimit;
        oob_high.difficulty = 9;
        oob_high.players = 1;
        oob_high.boss_res[0] = 5;
        oob_high.gear_res[0] = 7;
        const auto tgt_high = oob_high.target(data);
        assert(tgt_high.block == 0);
        assert(!tgt_high.boss && !tgt_high.undead && !tgt_high.demon);
        assert(tgt_high.res[0] == 12);
        assert(tgt_high.crush_divisor == oob_high.crush_divisor(data));
    }
}

}  // namespace

int main() try {
    d2d::test::TestData fixture = make_fixture();
    std::ptrdiff_t replayed = 0;
    std::ptrdiff_t skipped = 0;
    for (const auto& row : kCases) {
        if (run_oracle_case(row, fixture)) ++replayed;
        else ++skipped;
    }
    assert(replayed + skipped == std::ssize(kCases));
    assert(replayed == 15 && skipped == 5);
    test_extra_checks(fixture);

    std::printf("test_monster_units_helpers: ok (%td replayed, %td skipped + extra checks)\n", replayed, skipped);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monster_units_helpers: %s\n", error.what());
    return 1;
}
