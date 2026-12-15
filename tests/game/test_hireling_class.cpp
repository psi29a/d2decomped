// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Hireling class recognition (FUN_0063ee90 -> Monster::is_hireling,
// Monster::target().hireling, and Monster::crush_divisor()) against Game.exe 1.14d:
// - Resolves classes 0x10f, 0x152, 0x167, 0x230 (act5hire1), and 0x231 (act5hire2)
//   through game_data.mon_bin so Expansion-shifted Act 5 rows (561, 562) match and
//   unshifted non-hireling row 560 does not false-positive.
// Zero-MPQ regression test using d2d::test::TestData and tools/emu/hireling_class.py cases.

#include <ai/units.hpp>
#include <gamedata.hpp>
#include <test_data.hpp>
#include <uniques.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>

using namespace d2d::game;

namespace {

struct HirelingClassCase {
    int valid_ptr;
    int unit_type;
    int unit_cls;
    int want_kind;
    int want_is_hireling;
};

constexpr HirelingClassCase kOracleCases[] = {
#include "../hireling_class_cases.inc"
};

constexpr int kRowLimit = 660;
int d2d_row(int raw_cls) { return raw_cls >= 410 ? raw_cls + 1 : raw_cls; }

void build_lod_data(d2d::test::TestData& fixture) {
    auto& data = fixture.data;
    data.mon_bin.assign(std::size_t(kRowLimit - 1), 0);
    for (int idx = 0; idx < kRowLimit - 1; ++idx) data.mon_bin[std::size_t(idx)] = std::size_t(d2d_row(idx));
    data.monsters.types.resize(kRowLimit);
    data.monsters.types[561].boss_column = true;   // even boss-flagged hireling takes divisor 10
    data.monsters.types[562].boss_column = false;
}

}   // namespace

int main() try {
    d2d::test::TestData fixture;
    build_lod_data(fixture);
    const auto& data = fixture.data;

    std::ptrdiff_t checked = 0;
    for (const auto& row : kOracleCases) {
        Monster monster;
        monster.players = 4;
        monster.boss = d2d::rules::Boss::superunique;
        if (!row.valid_ptr || row.unit_type != 1) {
            assert(row.want_kind == 0 && row.want_is_hireling == 0);
        } else if (row.unit_cls < 0) {
            monster.type = row.unit_cls;
            assert(!monster.is_hireling(data));
            assert(row.want_is_hireling == 0);
        } else {
            monster.type = d2d_row(row.unit_cls);
            const bool expected = row.want_is_hireling != 0;
            assert(monster.is_hireling(data) == expected);
            assert(monster.target(data).hireling == expected);
            assert(monster.crush_divisor(data) == (expected ? 10 : 20));
        }
        ++checked;
    }

    // Explicit LoD row boundary checks around Expansion shift (+1 at >= 410):
    // mon_bin[0x22f]=560 (non-hireling), mon_bin[0x230]=561 (act5hire1), mon_bin[0x231]=562 (act5hire2).
    {
        Monster non_hire;
        non_hire.type = 560;
        assert(!non_hire.is_hireling(data));
        assert(!non_hire.target(data).hireling);
        assert(non_hire.crush_divisor(data) == 4);

        Monster act5_a;
        act5_a.type = 561;
        act5_a.players = 8;
        act5_a.boss = d2d::rules::Boss::superunique;
        assert(act5_a.is_hireling(data));
        assert(act5_a.target(data).hireling);
        assert(act5_a.crush_divisor(data) == 10);

        Monster act5_b;
        act5_b.type = 562;
        assert(act5_b.is_hireling(data));
        assert(act5_b.target(data).hireling);
        assert(act5_b.crush_divisor(data) == 10);
    }

    // Synthetic GameData with empty mon_bin falls back to raw bin indices.
    {
        GameData empty_bin;
        empty_bin.monsters.types.resize(kRowLimit);
        Monster synth;
        synth.type = 0x231;
        assert(synth.is_hireling(empty_bin));
        assert(synth.target(empty_bin).hireling);
        assert(synth.crush_divisor(empty_bin) == 10);
    }

    std::printf("test_hireling_class: %td oracle cases + LoD mon_bin/empty-bin checks passed\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_hireling_class: %s\n", error.what());
    return 1;
}
