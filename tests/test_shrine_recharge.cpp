// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The recharging shrines (FUN_005828e0, FUN_00582860, FUN_005828a0) against
// game.exe's answers (tools/emu/shrine_recharge.py). Needs no game data.
#include <shrines.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

namespace {

// game.exe's life and mana after the shrine of `code`.
struct OracleCase { int code; std::int64_t life, max_life, mana, max_mana, life_after, mana_after; };
constexpr OracleCase kOracleCases[] = {
#include "shrine_recharge_cases.inc"
};

}  // namespace

int main() try {
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases) {
        std::int64_t life = oracle_case.life, mana = oracle_case.mana;
        d2d::rules::ShrineRow shrine;
        shrine.code = oracle_case.code;
        d2d::rules::shrine_recharge(shrine, life, oracle_case.max_life, mana, oracle_case.max_mana);
        if ((life != oracle_case.life_after || mana != oracle_case.mana_after) && ++wrong <= 5)
            std::fprintf(stderr, "shrine %d: game.exe %lld / %lld, d2d %lld / %lld\n", oracle_case.code, static_cast<long long>(oracle_case.life_after),
                         static_cast<long long>(oracle_case.mana_after), static_cast<long long>(life), static_cast<long long>(mana));
    }
    assert(wrong == 0);
    std::puts("OK: the recharging shrines (codes 1..3)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_shrine_recharge: %s\n", error.what());
    return 1;
}
