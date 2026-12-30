// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Who a shrine's explosive potion bursts on (hit 3, FUN_005a9f90 -> FUN_005a9e10 -> FUN_0056bad0): the monsters
// round the potion. `--cases FILE` is the d2d side of tools/emu/potion_burst_reach.py: each case line `radius
// missile_x missile_y unit_x unit_y` (sHitPar1, then 16.16 subtiles) printed with ` | ` and 1 when
// Fight::shrine_potion_burst strikes the monster; with no argument, the frozen replay. Made-up rows (test_data.hpp):
// no game files needed.
#include <ai/units.hpp>
#include <character.hpp>
#include <d2s.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include "../case_input.hpp"

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <ios>
#include <istream>
#include <iterator>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

using namespace d2d::game;

namespace {

// The producer's bounds (potion_burst_reach.py parse): sHitPar1 -2..60 but not 0 (0 takes the skill's calc in
// game.exe, not traced for a shrine's potion), a coordinate's subtile 100..3000, the potion's place in its subtile
// 0x100..0xff00 (d2d's missiles fly as floats).
constexpr std::uint32_t kMissileFractionLow = 0x100u, kMissileFractionHigh = 0xff00u;
constexpr int kMinRadius = -2, kMaxRadius = 60;
constexpr std::uint32_t kLowest = 100u << 16, kHighest = (3000u << 16) | 0xffffu;
constexpr int kMonsterType = 1, kExplodingShrine = 21, kClvl = 20;
constexpr int kMapCells = 610;
constexpr int kLife = 1'000'000;
constexpr std::uint32_t kNowMs = 1000;

struct ReachCase {
    int radius = 0;
    std::uint32_t missile_x = 0, missile_y = 0, unit_x = 0, unit_y = 0;
};

// One case line, each field in its range; throws std::invalid_argument on anything else.
ReachCase parse_case(const std::string& line) {
    ReachCase row;
    std::istringstream fields{ line };
    const bool read = d2d::test::read_in(fields, row.radius, kMinRadius, kMaxRadius)
                   && d2d::test::read_in(fields, row.missile_x, kLowest, kHighest) && d2d::test::read_in(fields, row.missile_y, kLowest, kHighest)
                   && d2d::test::read_in(fields, row.unit_x, kLowest, kHighest) && d2d::test::read_in(fields, row.unit_y, kLowest, kHighest);
    const auto missile_fraction = [](std::uint32_t raw) { return (raw & 0xffffu) >= kMissileFractionLow && (raw & 0xffffu) <= kMissileFractionHigh; };
    if (!read || row.radius == 0 || !(fields >> std::ws).eof() || !missile_fraction(row.missile_x) || !missile_fraction(row.missile_y))
        throw std::invalid_argument("a case out of range: " + line);
    return row;
}

Fine at(std::uint32_t raw) {
    Fine fine;
    fine.raw = raw;
    return fine;
}

struct Arena {
    d2d::test::TestData fixture;
    Level level;
    World world{ &fixture.data, -1, -1 };
    Character hero;

    Arena() {
        fixture.monster(kMonsterType, "zombie");
        GameData::MissileInfo potion;
        potion.name = "explosivepotion";
        potion.id = 45;
        potion.range = 20;
        potion.vel = 12;
        potion.hit_func = 3;
        potion.etype = 1;                                   // fire, a fixed 50 so every strike shows
        potion.emin = potion.emax = 50;
        potion.hitshift = 8;
        fixture.data.missiles.emplace(potion.name, std::move(potion));
        level.id = 2;                                       // Blood Moor (not town)
        level.ds1 = d2d::ds1::Map(kMapCells, kMapCells, 1, 1);
        level.walk.assign(std::size_t(kMapCells * 5) * std::size_t(kMapCells * 5), 0);
        level.rooms.push_back({ .x = 0, .y = 0, .width = kMapCells, .height = kMapCells });
        hero.character_class = d2d::d2s::kDruid;
        hero.name = "Druid";
        world.enter(hero);
        world.level = &level;
        world.fight.enter(&level);
        world.fight.skill_level = [](int) { return 1; };
        auto& monster = world.fight.monsters.emplace_back();
        monster.type = kMonsterType;
        monster.id = 500;
    }

    // Whether the potion's burst (sHitPar1 the case's radius) at the missile's spot strikes the monster.
    bool struck(const ReachCase& row) {
        auto& fight = world.fight;
        auto& monster = fight.monsters.front();
        monster.mode = "NU";
        monster.stats.hit_points = monster.hit_points = kLife;
        monster.life_frac = 0;
        monster.unit.x = at(row.unit_x);
        monster.unit.y = at(row.unit_y);
        fight.pending.clear();
        fight.shrine_missiles(kExplodingShrine, at(row.missile_x), at(row.missile_y), kClvl, kNowMs);
        if (fight.pending.empty()) throw std::runtime_error("the shrine threw no potion");
        Missile potion = std::move(fight.pending.front());
        fight.pending.clear();
        potion.x = at(row.missile_x);
        potion.y = at(row.missile_y);
        potion.burst = row.radius;
        fight.shrine_potion_burst(potion, kNowMs);
        return monster.life_fine() != std::int64_t(kLife) * 256;
    }
};

int oracle_cases(Arena& arena, const char* path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error(std::string("can't read ") + path);
    std::string line;
    int count = 0;
    while (std::getline(input, line)) {
        if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
        if (++count > d2d::test::kMaxCases) throw std::invalid_argument("more cases than the test runs");
        const auto row = parse_case(line);
        std::printf("%d %u %u %u %u | %d\n", row.radius, row.missile_x, row.missile_y, row.unit_x, row.unit_y, int(arena.struck(row)));
    }
    if (count == 0) throw std::runtime_error("no case in the file");
    return 0;
}

// Made-up lines the reader refuses, as potion_burst_reach.py's parse does: a field missing or one too many, a
// radius of 0, under -2 or past 60, a coordinate under subtile 100, a potion on its subtile's edge.
void refused_cases() {
    for (const char* text : { "5 6586368 6586368 6553600", "5 6586368 6586368 6553600 6553600 1", "0 6586368 6586368 6553600 6553600",
                              "-3 6586368 6586368 6553600 6553600", "61 6586368 6586368 6553600 6553600", "5 6586368 6586368 6553599 6553600",
                              "5 6553600 6586368 6553600 6553600" }) {
        bool refused = false;
        try { static_cast<void>(parse_case(text)); } catch (const std::invalid_argument&) { refused = true; }
        if (!refused) throw std::runtime_error(std::string("the reader took a bad case: ") + text);
    }
    std::printf("OK: the reader refuses short and long lines and cases out of range\n");
}

// Spots both rules agree on: the potion's own subtile, well inside, well outside.
void plain_cases(Arena& arena) {
    constexpr std::uint32_t kCentre = (1000u << 16) | 0x8000u;
    const auto check = [&](std::uint32_t unit_x, bool expected) {
        if (arena.struck({ 5, kCentre, kCentre, unit_x, kCentre }) != expected)
            throw std::runtime_error("potion burst reach at " + std::to_string(unit_x >> 16));
    };
    check(kCentre, true);
    check(kCentre + (2u << 16), true);
    check(kCentre + (9u << 16), false);
    std::printf("OK: a shrine's potion bursts on its own spot and stops well past its radius\n");
}

// A radius under 0 strikes nothing, the potion's own subtile included (FUN_0056b7e0 returns at 0x56b80d).
void no_radius_cases(Arena& arena) {
    constexpr std::uint32_t kCentre = (1000u << 16) | 0x8000u;
    for (const int radius : { -1, -2 })
        if (arena.struck({ radius, kCentre, kCentre, kCentre, kCentre }))
            throw std::runtime_error("potion burst reach: a radius of " + std::to_string(radius) + " struck");
    std::printf("OK: a shrine's potion with a radius under 0 strikes nothing\n");
}

#include "../potion_burst_reach_cases.inc"

// The frozen replay (potion_burst_reach.py inc 1500 1): each case as game.exe's walk answered it.
void frozen_cases(Arena& arena) {
    int differ = 0;
    for (const auto& row : kPotionBurstReachCases)
        differ += int(arena.struck({ row.radius, row.missile_x, row.missile_y, row.unit_x, row.unit_y }) != (row.struck != 0));
    if (differ != 0) throw std::runtime_error("potion burst reach: " + std::to_string(differ) + " frozen cases differ from game.exe");
    std::printf("OK: %zu frozen explosive potion burst reach cases match game.exe\n", std::size(kPotionBurstReachCases));
}

}  // namespace

int main(int argc, char** argv) try {
    const bool oracle = argc == 3 && std::string_view(argv[1]) == "--cases";
    if (argc != 1 && !oracle) {
        std::fputs("usage: test_potion_burst_reach [--cases CASES]\n", stderr);
        return 2;
    }
    Arena arena;
    if (oracle) return oracle_cases(arena, argv[2]);
    refused_cases();
    plain_cases(arena);
    no_radius_cases(arena);
    frozen_cases(arena);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
