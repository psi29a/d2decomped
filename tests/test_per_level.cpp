// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// ItemStatCost op 2 (FUN_00626200 0x6262bc..0x626328): a per-level stat's
// total x the unit's level >> op param onto its op stat1, the source summed
// first; the maxima's in 256ths, 216 / 217 shifted by their ValShift 8, 242 not.
// Against stock 1.14d's, run by tools/emu/per_level_op.py on ItemStatCost's
// op 2 rows over the whole 32-bit range (per_level_cases.inc). With a cases
// file argument (per_level_op.py's `gen` output) it prints its `game` lines.

#include <case_input.hpp>
#include <combat.hpp>
#include <per_level.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <stdexcept>
#include <string>

namespace {

struct Case {
    std::int64_t source = 0, target = 0, param = 0, value_shift = 0, value = 0, level = 0, raw = 0, unit_type = 0, total = 0;
};

// The target's total for one case: its raw total, plus add_per_level's share
// for a player or monster (the callers' gate: panel_stats, player_fighter, the
// merc's gear, the finds). False when d2d's table has another row for the source.
bool answer(const Case& test, std::int64_t& total) {
    const auto rows = d2d::rules::per_level_rows();
    const auto row = std::ranges::find_if(rows, [&](const d2d::rules::PerLevelRow& each) { return each.source == test.source; });   // no narrowing
    if (row == rows.end() || row->target != test.target || row->shift != test.param || row->value_shift != test.value_shift) return false;
    d2d::rules::StatSum sum{};
    sum[std::size_t(row->source)] = test.value;
    total = test.raw;
    if (test.unit_type == 0 || test.unit_type == 1) {
        const auto maxima = d2d::rules::add_per_level(sum, test.level);
        if (row->target == 7) total += maxima.life;
        else if (row->target == 9) total += maxima.mana;
        else if (row->target == 11) total += maxima.stamina;
        else total += sum[std::size_t(row->target)];
    }
    total = std::int32_t(std::uint32_t(total));              // game.exe's dword
    return true;
}

}  // namespace

int main(int argc, char** argv) try {
    using namespace d2d::rules;
    if (argc > 1) {
        std::ifstream input(argv[1]);
        if (!input) throw std::runtime_error(std::string("can't open ") + argv[1]);
        int differs = 0;
        for (Case test; d2d::test::read_case(input, test.source, test.target, test.param, test.value_shift, test.value, test.level, test.raw, test.unit_type);) {
            std::int64_t total = 0;
            if (!answer(test, total)) {
                std::fprintf(stderr, "table differs for source %lld\n", static_cast<long long>(test.source));
                ++differs;
                continue;
            }
            std::printf("%lld\t%lld\t%lld\t%lld\t%lld\t%lld\n", static_cast<long long>(test.source), static_cast<long long>(test.value),
                        static_cast<long long>(test.level), static_cast<long long>(test.raw), static_cast<long long>(test.unit_type),
                        static_cast<long long>(total));
        }
        return differs == 0 ? 0 : 1;
    }
    const Case cases[] = {
#include "per_level_cases.inc"
    };
    for (const auto& test : cases) {
        std::int64_t total = 0;
        const bool known = answer(test, total);
        if (!known || total != test.total)
            std::fprintf(stderr, "FAIL: source %lld value %lld level %lld raw %lld: d2d %lld, game.exe %lld\n", static_cast<long long>(test.source),
                         static_cast<long long>(test.value), static_cast<long long>(test.level), static_cast<long long>(test.raw),
                         static_cast<long long>(total), static_cast<long long>(test.total));
        assert(known && total == test.total);
    }

    StatSum sum{};
    sum[220] = 4;                                             // str/lvl: 4 x 10 >> 3 = 5
    sum[224] = 10;                                            // att/lvl, op param 1: 10 x 10 >> 1 = 50
    sum[19] = 100;                                            // onto the flat to-hit already there
    sum[230] = 8;                                             // res-cold/lvl -> 43
    sum[237] = 8;                                             // abs-pois/lvl -> item_absorbmagic (147), as the table has it
    sum[240] = 12;                                            // mag%/lvl -> 80: 15
    sum[245] = 3;                                             // att-dem/lvl, op param 1 -> 123: 15
    sum[216] = 3;                                             // hp/lvl: (3 << 8) x 10 >> 3 = 960, 3.75 life
    sum[217] = 8;                                             // mana/lvl: 2560, 10 mana
    sum[242] = 8;                                             // stam/lvl: 8 x 10 >> 3 = 10 256ths
    const auto maxima = add_per_level(sum, 10);
    assert(sum[0] == 5 && sum[19] == 150 && sum[43] == 10 && sum[147] == 10 && sum[80] == 15 && sum[123] == 15);
    assert(maxima.life == 960 && maxima.mana == 2560 && maxima.stamina == 10);
    assert(sum[7] == 0 && sum[9] == 0 && sum[11] == 0);       // the maxima aren't in the sum
    assert(sum[220] == 4 && sum[216] == 3);                   // the sources stay
    // Summed first, shifted once: 5 + 3 str/lvl at level 1 is 1, each alone 0.
    StatSum two{};
    two[220] = 5 + 3;
    add_per_level(two, 1);
    assert(two[0] == 1);
    // Sandstorm Trek's stam/lvl 8 at level 99: 99 256ths, not a whole point.
    StatSum trek{};
    trek[242] = 8;
    const auto trek_maxima = add_per_level(trek, 99);
    assert(trek_maxima.stamina == 99);
    // No level, no share (the base must be over 0).
    StatSum none{};
    none[220] = 8;
    const auto none_maxima = add_per_level(none, 0);
    assert(none_maxima.life == 0 && none[0] == 0);
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_per_level: %s\n", error.what());
    return 1;
}
