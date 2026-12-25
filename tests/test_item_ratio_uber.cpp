// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// FUN_0062b4d0: which item bases select an Uber ItemRatio row.
#include <drops.hpp>
#include <rules.hpp>

#include <array>
#include <cassert>
#include <cstdio>
#include <exception>
#include <string>

namespace {

struct Case {
    int family, tier, potion, quest, uber;
};

constexpr Case kCases[] = {
#include "test_item_ratio_uber_cases.inc"
};

}  // namespace

int main() try {
    using namespace d2d::rules;
    constexpr std::array kFamilies{ "misc", "weap", "armo" };
    constexpr std::array kCodes{ "bas", "exc", "elt" };
    for (const auto& test : kCases) {
        const std::string type = test.potion ? "tpot" : "test";
        const std::string code = kCodes[test.tier];
        for (const bool class_specific : { false, true }) {
            Tables tables;
            tables.item_info[code] = { .type = type };
            tables.item_base[code] = { .level = 10, .ubercode = "exc", .ultracode = "elt", .quest = test.quest };
            tables.types[type].equiv[0] = kFamilies[test.family];
            if (class_specific) tables.types[type].cls = "ama";
            // Make the four rows return distinct qualities without a random win.
            constexpr std::array kQuality{ 7, 5, 4, 3 };
            constexpr std::array kOddsRow{ 0, 1, 3, 4 };
            for (std::size_t row = 0; row < kQuality.size(); ++row) {
                for (auto& odds : tables.quality_ratio[row]) odds = { 100000, 1, 0 };
                tables.quality_ratio[row][kOddsRow[row]].base = 0;
            }
            const auto row = std::size_t((class_specific ? 2 : 0) + test.uber);
            Rng drop_seed{ 3 }, stand_seed{ 3 };
            const int drop_quality = roll_quality(tables, code, 10, {}, drop_seed);
            const int rack_quality = stand_quality(tables, code, 10, stand_seed, false, false);
            assert(drop_quality == kQuality[row]);
            assert(rack_quality == (test.quest ? 2 : kQuality[row]));
        }
    }
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
