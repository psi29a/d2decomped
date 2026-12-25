// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// FUN_005c25c0: the Hell Bovine flag gates set 29 before forcing or rolling a row.
#include <d2s_items.hpp>
#include <item_gen.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

namespace {

struct Case {
    int flags, level, forced;
    std::uint32_t seed;
    int row;
    std::uint32_t low, high;
};

constexpr Case kCases[] = {
#include "test_cow_king_set_cases.inc"
};

}  // namespace

int main() try {
    using namespace d2d::rules;
    Tables tables;
    tables.sets = {
        { .code = "cap", .level = 10, .rarity = 0, .set = 29, .version = 100 },
        { .code = "cap", .level = 20, .rarity = 3, .set = 1, .version = 100 },
        { .code = "skp", .level = 1, .rarity = 1, .set = 2, .version = 100 },
    };
    for (const auto& test : kCases) {
        Rng seed{ test.seed };
        const auto item = roll_item(tables, "cap", test.level, 5, seed, nullptr, nullptr,
                                    (test.flags & 1) != 0, 0, test.forced);
        assert((item.quality == 5 ? item.set_id : -1) == test.row);
        // Stock leaves a failed request to the caller. D2D makes the
        // fallback in roll_item, so compare the seed only on a set pick.
        if (test.row >= 0) assert(seed.low == test.low && seed.high == test.high);
    }
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
