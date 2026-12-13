// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Whom a Cursed boss's hit hook (FUN_005a2530) curses. `--cursed-hit` is the
// d2d side of tools/emu/cursed_hit.py: it reads its cases (`low high mlvl
// radius struck n (type x y alive) x n`, x and y in 16.16 subtiles) and prints
// each with `| low lvl i j ..`: the boss's seed low after ai.cpp's
// cursed_hit, the level of the Amplify Damage put (`-` none) and the foes it
// was put on, ascending. Typed-in rows (test_data.hpp); no game data.
// Without arguments, fixed cases: the radius held to 40, a dead unit and a
// unit past it left out.

#include <ai.hpp>
#include <ai/units.hpp>
#include <case_input.hpp>
#include <rules.hpp>
#include <test_data.hpp>
#include <uniques.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iostream>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kAmplify = 66;

struct Unit { std::uint32_t x = 0, y = 0; bool alive = true; };   // 16.16 subtiles

struct Result {
    std::uint32_t low = 0;
    int level = -1;                    // -1: none put
    std::vector<int> cursed;
    bool operator==(const Result&) const = default;
};

// The boss's hook on one hit: a unique Cursed boss of level `mlvl`, Amplify Damage's aurarange `radius`.
Result hit(d2d::rules::Rng seed, int mlvl, int radius, int struck, const std::vector<Unit>& units) {
    d2d::test::TestData test;
    test.skill(kAmplify, "Amplify Damage").aurarange.code = { { d2d::rules::Calc::Const, radius } };
    Monster boss;
    boss.boss = d2d::rules::Boss::unique;
    boss.mods = { d2d::rules::umod::curse };
    boss.stats.level = mlvl;
    boss.seed = seed;
    std::vector<Foe> foes(units.size());
    for (std::size_t k = 0; k < units.size(); ++k) {
        Fine x, y;
        x.raw = units[k].x;
        y.raw = units[k].y;
        foes[k].x = x;
        foes[k].y = y;
        foes[k].alive = units[k].alive;
    }
    cursed_hit(test.data, boss, foes, foes[std::size_t(struck)]);
    Result result{ boss.seed.low };
    for (std::size_t k = 0; k < foes.size(); ++k)
        if (foes[k].cursed.skill == kAmplify) {
            result.level = foes[k].cursed.level;
            result.cursed.push_back(int(k));
        }
    return result;
}

// --cursed-hit: reads cursed_hit.py's cases and prints each with whom the hook cursed.
int hit_cases() {
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        std::istringstream fields(line);
        d2d::rules::Rng seed;
        int mlvl = 0, radius = 0, struck = 0, count = 0;
        constexpr int kMaxUnits = 8;
        constexpr std::uint32_t kLast = 500u * 65536 - 1;           // the test level's 500 subtiles, 16.16
        const bool head = d2d::test::read_in(fields, seed.low, 0u, 0xFFFFFFFFu) && d2d::test::read_in(fields, seed.high, 0u, 0xFFFFFFFFu)
            && d2d::test::read_in(fields, mlvl, 0, 1000) && d2d::test::read_in(fields, radius, -1000, 1000)
            && d2d::test::read_in(fields, struck, 0, kMaxUnits - 1) && d2d::test::read_in(fields, count, 1, kMaxUnits) && struck < count;
        std::vector<Unit> units(head ? std::size_t(count) : 0);
        bool read = head;
        for (auto& unit : units) {
            int type = 0, alive = 0;
            read = read && d2d::test::read_in(fields, type, 0, 1) && d2d::test::read_in(fields, unit.x, 0u, kLast)
                && d2d::test::read_in(fields, unit.y, 0u, kLast) && d2d::test::read_in(fields, alive, 0, 1);
            unit.alive = alive != 0;
        }
        if (!read || !units[std::size_t(struck)].alive) {
            std::fprintf(stderr, "malformed case: %s\n", line.c_str());
            return 1;
        }
        const auto result = hit(seed, mlvl, radius, struck, units);
        std::string shown = std::to_string(result.low) + (result.level < 0 ? " -" : " " + std::to_string(result.level));
        for (const int index : result.cursed) shown += " " + std::to_string(index);
        std::printf("%s | %s\n", line.c_str(), shown.c_str());
    }
    return 0;
}

// A unit at subtile `x`, `y` plus `fraction` 65536ths of one on each.
Unit at(int x, int y, std::uint32_t fraction = 0, bool alive = true) {
    return { (std::uint32_t(x) << 16) + fraction, (std::uint32_t(y) << 16) + fraction, alive };
}

// The fixed cases: radius 3 round the first unit, a seed whose draw curses (Rng(3): low & 3 is 1).
int checks() {
    const auto cursed = [](const std::vector<Unit>& units) { return hit(d2d::rules::Rng(3), 24, 3, 0, units).cursed; };
    using Indices = std::vector<int>;
    const Indices past = cursed({ at(200, 200, 0xFFFF), at(204, 200) });
    assert((past == Indices{ 0 }));                             // whole 4 > 3: out, however near
    const Indices corpse = cursed({ at(200, 200), at(201, 200, 0, false) });
    assert((corpse == Indices{ 0 }));                           // a dead one isn't found
    const auto clamp = hit(d2d::rules::Rng(3), 24, 99, 0, { at(200, 200), at(240, 200), at(241, 200) });
    assert((clamp.cursed == Indices{ 0, 1 } && clamp.level == 24 / 5 + 1));   // the radius held to 40
    std::puts("OK: a Cursed boss's hook: radius held to 40, the dead and the far left out (FUN_005a2530)");
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1 && std::string_view(argv[1]) == "--cursed-hit") return hit_cases();
    return checks();
} catch (const std::exception& error) {
    std::printf("test_cursed_hit: %s\n", error.what());
    return 1;
}
