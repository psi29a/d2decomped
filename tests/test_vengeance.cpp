// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Vengeance's elements, as tools/emu/vengeance.py runs game.exe's FUN_005cfe10: `--vengeance` reads its cases
// (`weapon wield s21 s22 s23 s24 fire cold ltng m329 m330 m331 low high`) and prints each with
// `| fire cold lightning low high`: rules::vengeance_base on stats 21 / 22 (23 / 24 when armed and two-handed)
// and the seed, then each element's rules::vengeance_pct of it (MulDiv). Without arguments: a few typed-in numbers, and a
// player_blow whose elements are of that base, not of the physical. `--vengeance-chill` reads tools/emu/vengeance_chill.py's
// cases (`share elen cold_min cold_max cold_len srcdam`) and prints each with `| length` (rules::vengeance_chill_length).

#include <case_input.hpp>
#include <combat.hpp>
#include <points.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iostream>
#include <sstream>
#include <string>
#include <string_view>

namespace {

int vengeance_cases() {
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        std::istringstream fields(line);
        int weapon = 0, wield = 0, s21 = 0, s22 = 0, s23 = 0, s24 = 0, fire = 0, cold = 0, ltng = 0, m329 = 0, m330 = 0, m331 = 0;
        std::uint32_t low = 0, high = 0;
        if (!(fields >> weapon >> wield >> s21 >> s22 >> s23 >> s24 >> fire >> cold >> ltng >> m329 >> m330 >> m331 >> low >> high)) {
            std::fprintf(stderr, "malformed case: %s\n", line.c_str());
            return 1;
        }
        d2d::rules::Rng seed;
        seed.low = low;
        seed.high = high;
        const bool two_handed = weapon != 0 && wield == 2;
        const int base = d2d::rules::vengeance_base(weapon != 0, two_handed ? s23 : s21, two_handed ? s24 : s22, seed);
        const auto share = [&](int pct, int mastery) { return d2d::rules::mul_div(base, d2d::rules::vengeance_pct(pct, mastery), 100); };
        std::printf("%s | %d %d %d %u %u\n", line.c_str(), share(fire, m329), share(cold, m331), share(ltng, m330), seed.low, seed.high);
    }
    return 0;
}

int chill_cases() {
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        std::istringstream fields(line);
        int share = 0, elen = 0, cold_min = 0, cold_max = 0, cold_len = 0, srcdam = 0;
        using d2d::test::read_in;   // bounded so the shift and the SrcDam product stay in an int
        if (!read_in(fields, share, -(1 << 27), 1 << 27) || !read_in(fields, elen, -0x10000, 0x10000) || !read_in(fields, cold_min, -0x10000, 0x10000)
            || !read_in(fields, cold_max, -0x10000, 0x10000) || !read_in(fields, cold_len, -0x10000, 0x10000) || !read_in(fields, srcdam, 1, 255)
            || cold_min != cold_max) {   // the oracle's cases draw nothing: min == max
            std::fprintf(stderr, "malformed case: %s\n", line.c_str());
            return 1;
        }
        // The gear's cold (min == max: no draw) joins the share in 256ths as player_blow adds it.
        const int cold_fine = share + (cold_min > 0 ? cold_min << 8 : 0);
        std::printf("%s | %d\n", line.c_str(), d2d::rules::vengeance_chill_length(elen, cold_fine, cold_len, srcdam));
    }
    return 0;
}

int checks() {
    using d2d::rules::vengeance_base;
    using d2d::rules::vengeance_pct;
    d2d::rules::Rng seed{ 1 };
    // 10..20 in 256ths: 2560 + a draw below 2560.
    const int base = vengeance_base(true, 10, 20, seed);
    assert(base >= 2560 && base < 5120);
    // Bare-handed, 21 at least 1 and 22 at least 2: 256 + a draw below 256.
    const int bare = vengeance_base(false, 0, 0, seed);
    assert(bare >= 256 && bare < 512);
    // A high not above the low takes the low + a point.
    const int flat = vengeance_base(true, 12, 12, seed);
    assert(flat >= 3072 && flat < 3328);
    // 70 % with a mastery of 20: 70 + 14 = 84 %; none on 0 %.
    assert(vengeance_pct(70, 0) == 70 && vengeance_pct(70, 20) == 84 && vengeance_pct(0, 50) == 0);
    // In a blow: 100 % fire of a 10..10 base is 10 points of fire, whatever the physical rolled.
    d2d::rules::Fighter fighter;
    fighter.phys_lo = fighter.phys_hi = 500 << 8;
    fighter.attack_rating = 100000;
    fighter.armed = true;
    fighter.stat_lo = fighter.stat_hi = 10;
    d2d::rules::Target target;
    target.level = 1;
    const d2d::rules::Swing swing{ .vengeance = true, .fire_pct = 100 };
    d2d::rules::Rng rng{ 7 };
    for (int tries = 0; tries < 50; ++tries) {
        const auto blow = d2d::rules::player_blow(fighter, target, 30, rng, swing);
        if (!blow.hit) continue;
        assert(blow.damage - blow.phys == 10);                     // the base is 10 + a draw below a point, that part in frac
        std::puts("OK: Vengeance's elements are its own base's share");
        // The chill: ELen (40) + the gear's stat 56 (30) with a cold share over 0 (FUN_0057b7d0 0x57bbf1), one length.
        fighter.cold_len = 30;
        const d2d::rules::Swing cold{ .vengeance = true, .cold_pct = 50, .cold_len = 40 };
        for (int more = 0; more < 50; ++more) {
            const auto chilled = d2d::rules::player_blow(fighter, target, 30, rng, cold);
            if (!chilled.hit) continue;
            assert(chilled.chill_ticks == 40 + 30);
            std::puts("OK: Vengeance chills for ELen and the gear's cold length together");
            return 0;
        }
        std::puts("FAIL: no cold hit");
        return 1;
    }
    std::puts("FAIL: no hit");
    return 1;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1 && std::string_view(argv[1]) == "--vengeance") return vengeance_cases();
    if (argc > 1 && std::string_view(argv[1]) == "--vengeance-chill") return chill_cases();
    return checks();
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_vengeance: %s\n", error.what());
    return 1;
}
