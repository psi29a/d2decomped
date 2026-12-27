// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A stat point spent (FUN_0054bd10 -> FUN_00570d60) and Akara's reset
// (FUN_00570c80), with life, mana and stamina (FUN_00570a80,
// FUN_00570b60), against stock 1.14d's own, run by
// tools/emu/stat_point_pools.py: rules::spend_stat_points, rules::respec.
// No game data needed at runtime. Without arguments it replays
// tests/stat_point_pools_cases.inc (stat_point_pools.py gen 1000 1, game,
// inc). With a file argument (the oracle's `gen` cases or its `game`
// output) it prints each case line with d2d's stats after, to diff
// against the `game` output.
#include <case_input.hpp>
#include <d2s_items.hpp>
#include <points.hpp>
#include <rules.hpp>

#include <array>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <fstream>
#include <sstream>
#include <string>
#include <utility>

namespace {

constexpr std::size_t kInputs = 24;
constexpr std::size_t kOutputs = 11;
using Inputs = std::array<long long, kInputs>;
using Outputs = std::array<long long, kOutputs>;

// The fields of a case line, in the oracle's order.
enum Field : std::size_t { kOp, kStat, kCount, kLifeQ, kStaminaQ, kManaQ, kBaseStr, kBaseEne, kBaseDex, kBaseVit,
                           kInStr, kInEne, kInDex, kInVit, kPoints, kInLife, kInMaxLife, kGearLife, kInMana, kInMaxMana,
                           kGearMana, kInStamina, kInMaxStamina, kGearStamina };

// d2d's character stats hold the maxima as totals (gear in: Fight::own_stat).
// Each oracle field's range: a below-base stat (0 up) stays valid, and a
// pool's sum with its gear share can't overflow.
constexpr long long kBig = 1LL << 28;
constexpr long long kHighOf(std::size_t field) { return field == kOp ? 1 : field == kStat ? 15 : field == kCount ? 100 : field >= kLifeQ && field <= kManaQ ? 255 : kBig; }
constexpr long long kLowOf(std::size_t field) { return field == kCount ? 1 : 0; }

Outputs run(const Inputs& inputs) {
    using namespace d2d::d2s;
    Stats stats;
    const std::array<std::pair<int, Field>, 5> plain{ { { kStr, kInStr }, { kEne, kInEne }, { kDex, kInDex }, { kVit, kInVit }, { kStatPts, kPoints } } };
    for (const auto& [stat, field] : plain) stats.values[std::size_t(stat)] = inputs[field];
    stats.values[kLife] = inputs[kInLife];
    stats.values[kMaxLife] = inputs[kInMaxLife] + inputs[kGearLife];
    stats.values[kMana] = inputs[kInMana];
    stats.values[kMaxMana] = inputs[kInMaxMana] + inputs[kGearMana];
    stats.values[kStamina] = inputs[kInStamina];
    stats.values[kMaxStamina] = inputs[kInMaxStamina] + inputs[kGearStamina];
    const d2d::rules::ClassGains gains{ .life_per_vit = int(inputs[kLifeQ]), .stamina_per_vit = int(inputs[kStaminaQ]), .mana_per_energy = int(inputs[kManaQ]) };
    if (inputs[kOp] == 0)
        static_cast<void>(d2d::rules::spend_stat_points(stats, int(inputs[kStat]), int(inputs[kCount]), gains));   // the count spent isn't compared
    else
        d2d::rules::respec(stats, { int(inputs[kBaseStr]), int(inputs[kBaseEne]), int(inputs[kBaseDex]), int(inputs[kBaseVit]) }, gains);
    return { stats.values[kStr], stats.values[kEne], stats.values[kDex], stats.values[kVit], stats.values[kStatPts],
             stats.values[kLife], stats.values[kMaxLife], stats.values[kMana], stats.values[kMaxMana], stats.values[kStamina],
             stats.values[kMaxStamina] };
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc < 2) {
        struct Case { Inputs inputs; Outputs out; };
        const Case cases[] = {
#include "stat_point_pools_cases.inc"
        };
        int failed = 0;
        for (const auto& row : cases) {
            if (run(row.inputs) == row.out) continue;
            if (++failed <= 5) std::fprintf(stderr, "FAIL: op %lld stat %lld count %lld: d2d differs from game.exe\n", row.inputs[kOp], row.inputs[kStat], row.inputs[kCount]);
        }
        if (failed != 0) {
            std::fprintf(stderr, "%d of %zu cases differ\n", failed, sizeof(cases) / sizeof(cases[0]));
            return 1;
        }
        std::printf("OK: %zu stat point and reset cases as game.exe's\n", sizeof(cases) / sizeof(cases[0]));
        return 0;
    }
    std::array<long long, kInputs> low{}, high{};
    for (std::size_t field = 0; field < kInputs; ++field) {
        low[field] = kLowOf(field);
        high[field] = kHighOf(field);
    }
    std::ifstream input(argv[1]);
    if (!input) {
        std::fprintf(stderr, "test_stat_point_pools: cannot open %s\n", argv[1]);
        return 1;
    }
    std::string line;
    int line_number = 0;
    while (std::getline(input, line)) {
        ++line_number;
        if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
        std::istringstream fields(line);
        long long id = 0;
        Inputs inputs{};
        bool read = static_cast<bool>(fields >> id);
        for (std::size_t field = 0; read && field < kInputs; ++field) read = d2d::test::read_in(fields, inputs[field], low[field], high[field]);
        if (!read) {
            std::fprintf(stderr, "test_stat_point_pools: %s:%d: not a case line (want 25 numbers, each in its range: op 0 / 1, stat 0..15, count 1..100, quarters 0..255, stats and pools 0..2^28)\n", argv[1], line_number);
            return 1;
        }
        std::printf("%lld", id);
        for (const auto value : inputs) std::printf("\t%lld", value);
        for (const auto value : run(inputs)) std::printf("\t%lld", value);
        std::printf("\n");
    }
    if (input.bad() || !input.eof()) {
        std::fprintf(stderr, "test_stat_point_pools: %s: read error after line %d\n", argv[1], line_number);
        return 1;
    }
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_stat_point_pools: %s\n", error.what());
    return 1;
}
