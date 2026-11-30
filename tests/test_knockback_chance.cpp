// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A knockback's chance by its target: Psychic Hammer's do (FUN_005d3140)
// and Dragon Talon's last kick (FUN_005d5a30), frozen from
// tools/emu/knockback_chance.py: which calc each reads, at which level,
// the knockback and the caster's seed after. With a file of the oracle's
// `game` lines, checks those instead.

#include <case_input.hpp>
#include <rules.hpp>
#include <skills.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <iterator>
#include <stdexcept>

namespace {

struct Side { int calc, level, knockback; std::uint32_t low_after, high_after; };
struct Case {
    int kind, cls, boss, flags, slvl, level, kicks;
    std::uint32_t low, high;
    std::array<int, 4> chances;
    Side hammer, talon;
};

constexpr Case kCases[] = {
#include "knockback_chance_cases.inc"
};

constexpr std::array<int, 5> kHirelings = { 0x10f, 0x152, 0x167, 0x230, 0x231 };

bool side_matches(const Case& test, const Side& side, bool talon) {
    d2d::rules::Rng seed{ test.low };
    seed.high = test.high;
    const bool monster = test.kind == 1;
    const bool hireling = monster && std::ranges::contains(kHirelings, test.cls);
    const int column = d2d::rules::knockback_calc(test.kind == 0 || hireling, monster && test.boss != 0, monster && (test.flags & 8) != 0);
    int calc = column + 1, chance = test.chances[std::size_t(column)];
    if (talon && test.kicks != 1) calc = 0, chance = 0;          // not the last kick: nothing decided
    else if (talon && column == 0) calc = 0, chance = 100;       // Talon keeps 100 in calc1's place
    const bool knockback = d2d::rules::knockback_roll(chance, seed);
    return side.calc == calc && (calc == 0 || side.level == test.slvl) && side.knockback == int(knockback) && side.low_after == seed.low
           && side.high_after == seed.high;
}

bool matches(const Case& test) { return side_matches(test, test.hammer, false) && side_matches(test, test.talon, true); }

}  // namespace

int main(int argc, char** argv) try {
    std::size_t count = 0;
    if (argc > 1) {
        std::ifstream file(argv[1]);
        if (!file) throw std::runtime_error("cannot read the case file");
        Case test{};
        auto& hammer = test.hammer;
        auto& talon = test.talon;
        while (d2d::test::read_case(file, test.kind, test.cls, test.boss, test.flags, test.slvl, test.level, test.kicks, test.low, test.high, test.chances[0],
                                    test.chances[1], test.chances[2], test.chances[3], hammer.calc, hammer.level, hammer.knockback, hammer.low_after,
                                    hammer.high_after, talon.calc, talon.level, talon.knockback, talon.low_after, talon.high_after)) {
            if (!matches(test)) throw std::runtime_error("a case differs from game.exe");
            ++count;
        }
        if (count == 0) throw std::runtime_error("the case file has no case");
    } else {
        for (const auto& test : kCases) assert(matches(test));
        count = std::size(kCases);
    }
    std::printf("OK: %zu knockback chances match game.exe\n", count);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_knockback_chance: %s\n", error.what());
    return 1;
}
