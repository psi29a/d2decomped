// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Thorns' damage back on the striker, as tools/emu/thorns_aura.py runs game.exe's FUN_005d10c0 and then FUN_0057c1e0:
// `--thorns-aura` reads its cases (`striker hireling pct physical dr_pct dr_flat holder boss share`) and prints each with
// `| applied physical total`: rules::thorns_back_fine, then the striker's reduction (reduce_fine_signed, flat before
// the percent; a player's or a hireling's percent at most 50, as make_fighter has it). d2d's callers are a monster's
// swing and a pet's hit (resisted_fine on res[0], no flat: the same at flat 0); none passes a player or hireling striker
// yet. Without arguments: a few typed-in numbers.

#include <case_input.hpp>
#include <combat.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <exception>
#include <iostream>
#include <sstream>
#include <string>
#include <string_view>

namespace {

int thorns_cases() {
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        std::istringstream fields(line);
        int striker = 0, hireling = 0, pct = 0, physical = 0, dr_pct = 0, dr_flat = 0, holder = 0, boss = 0, share = 0;
        // Bounded so pct + 4, MulDiv and dr_flat x 256 stay in an int (case_input.hpp).
        using d2d::test::read_in;
        if (!read_in(fields, striker, 0, 1) || !read_in(fields, hireling, 0, 1) || !read_in(fields, pct, -0x10000, 0x10000)
            || !read_in(fields, physical, -(1 << 27), 1 << 27) || !read_in(fields, dr_pct, -1000, 1000) || !read_in(fields, dr_flat, -0x10000, 0x10000)
            || !read_in(fields, holder, 0, 1) || !read_in(fields, boss, 0, 1) || !read_in(fields, share, 0, 1000)) {
            std::fprintf(stderr, "malformed case: %s\n", line.c_str());
            return 1;
        }
        const auto back = d2d::rules::thorns_back_fine(physical, pct, striker == 0 || hireling != 0);
        if (!back) {
            std::printf("%s | 0 0 0\n", line.c_str());
            continue;
        }
        // A player's or a hireling's damage reduction is at most 50 (FUN_0057be00 0x57bed5), as make_fighter caps dr_pct.
        const bool capped = striker == 0 || hireling != 0;
        // FUN_0057c060's pair share for the units the oracle makes (the holder a monster, no flag 0x80000000): a player
        // struck by a hireling's record 17, a hireling's on a hireling 25, on a boss the difficulty's
        // HireableBossDamagePercent (ai.cpp's, for the merc), else 100; rules::pair_fine on a field over 0.
        const int pair = striker == 0 ? (holder != 0 ? 17 : 100) : holder != 0 && hireling != 0 ? 25 : holder != 0 && boss != 0 ? share : 100;
        const int paired = d2d::rules::pair_fine(*back, pair);
        const int reduced = d2d::rules::reduce_fine_signed(paired, capped ? std::min(dr_pct, 50) : dr_pct, dr_flat);
        std::printf("%s | 1 %d %d\n", line.c_str(), reduced, reduced);
    }
    return 0;
}

int checks() {
    using d2d::rules::thorns_back_fine;
    assert(thorns_back_fine(10000, 12, false) == 1200);       // a monster: the whole 12 % of the physical
    assert(thorns_back_fine(10000, 12, true) == 200);         // a player or a hireling: (12 + 4) / 8 = 2 %
    assert(!thorns_back_fine(10000, 3, true));                // (3 + 4) / 8 = 0: nothing
    assert(!thorns_back_fine(10000, 0, false));
    assert(thorns_back_fine(0, 50, false) == 0);              // a record of 0 still goes (its event 4)
    // The pair share is MulDiv (FUN_00483360): a field over 0x100000 divides first, 0x200000 x 17 % is 20971 x 17.
    assert(d2d::rules::pair_fine(0x200000, 17) == 20971 * 17 && d2d::rules::pair_fine(1000, 17) == 170 && d2d::rules::pair_fine(-5, 17) == -5);
    d2d::rules::Target struck;
    struck.pair_pct = 17;
    assert(struck.paired(0x200000) == 20971 * 17);
    std::puts("OK: Thorns' percent back");
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1 && std::string_view(argv[1]) == "--thorns-aura") return thorns_cases();
    return checks();
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_thorns_aura: %s\n", error.what());
    return 1;
}
