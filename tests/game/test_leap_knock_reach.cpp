// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Who Leap's landing knocks back (do 77's blast, FUN_0056bad0 from 0x5da443): the monsters round the leaper.
// `--cases FILE` is the d2d side of tools/emu/leap_knock_reach.py: each case line `radius leaper_x leaper_y unit_x
// unit_y` (16.16 subtiles) printed with ` | ` and 1 when Fight::hurt_side's landing puts the monster in KB; with no
// argument, the frozen replay. Made-up rows (test_data.hpp): no game files needed.
#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <level.hpp>
#include <skills.hpp>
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
#include <span>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

using namespace d2d::game;

namespace {

// The producer's bounds (leap_knock_reach.py parse): a coordinate's subtile 100..3000, the leaper's place in its
// subtile 0x100..0xff00, the radius -2..60.
constexpr int kMinRadius = -2, kMaxRadius = 60;
constexpr std::uint32_t kLowest = 100u << 16, kHighest = (3000u << 16) | 0xffffu;
constexpr std::uint32_t kLeaperFractionLow = 0x100u, kLeaperFractionHigh = 0xff00u;
constexpr int kLeap = 1, kMonsterType = 1;
constexpr int kMapCells = 610;
constexpr std::uint32_t kLandMs = 1000;

struct ReachCase {
    int radius = 0;
    std::uint32_t leaper_x = 0, leaper_y = 0, unit_x = 0, unit_y = 0;
};

// One case line, each field in its range; throws std::invalid_argument on anything else.
ReachCase parse_case(const std::string& line) {
    ReachCase row;
    std::istringstream fields{ line };
    const bool read = d2d::test::read_in(fields, row.radius, kMinRadius, kMaxRadius)
                   && d2d::test::read_in(fields, row.leaper_x, kLowest, kHighest) && d2d::test::read_in(fields, row.leaper_y, kLowest, kHighest)
                   && d2d::test::read_in(fields, row.unit_x, kLowest, kHighest) && d2d::test::read_in(fields, row.unit_y, kLowest, kHighest);
    const auto leaper_fraction = [](std::uint32_t raw) { return (raw & 0xffffu) >= kLeaperFractionLow && (raw & 0xffffu) <= kLeaperFractionHigh; };
    if (!read || !(fields >> std::ws).eof() || !leaper_fraction(row.leaper_x) || !leaper_fraction(row.leaper_y))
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

    Arena() {
        auto& type = fixture.monster(kMonsterType, "zombie");
        type.can_get_hit = type.can_knock_back = true;
        auto& leap = fixture.skill(kLeap, "Leap");
        leap.srvdofunc = d2d::rules::ServerDoFunction::kLeap;
        level.id = 2;
        level.ds1 = d2d::ds1::Map(kMapCells, kMapCells, 1, 1);
        level.walk.assign(std::size_t(kMapCells * 5) * std::size_t(kMapCells * 5), 0);
        world.level = &level;
        world.fight.enter(&level);
        auto& monster = world.fight.monsters.emplace_back();
        monster.type = kMonsterType;
        monster.id = 500;
        monster.stats.hit_points = monster.hit_points = 100;
    }

    // Whether the landing at the leaper's spot puts the monster in KB.
    bool knocks(const ReachCase& row) {
        fixture.data.skills.rows[std::size_t(kLeap)].calc[0].code = { { d2d::rules::Calc::Const, row.radius } };
        auto& monster = world.fight.monsters.front();
        monster.mode = "NU";
        monster.unit.x = at(row.unit_x);
        monster.unit.y = at(row.unit_y);
        auto& actor = *world.actor;
        const float to_x = at(row.leaper_x), to_y = at(row.leaper_y);
        actor.player.x = at(row.leaper_x);
        actor.player.y = at(row.leaper_y);
        actor.leap = Fight::Leap{ to_x, to_y, to_x, to_y, 0, kLandMs, kLeap, 1 };
        std::vector<Foe> side(2);
        side[0].alive = true;
        world.fight.hurt_side(std::span<Foe>(side), kLandMs);
        if (actor.leap) throw std::runtime_error("the leap didn't land");
        return monster.mode == "KB";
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
        std::printf("%d %u %u %u %u | %d\n", row.radius, row.leaper_x, row.leaper_y, row.unit_x, row.unit_y, int(arena.knocks(row)));
    }
    if (count == 0) throw std::runtime_error("no case in the file");
    return 0;
}

// Made-up lines the reader refuses, as leap_knock_reach.py's parse does: a field missing or one too many, a
// radius under -2 or past 60, a coordinate under subtile 100, a leaper on its subtile's edge.
void refused_cases() {
    for (const char* text : { "5 6586368 6586368 6553600", "5 6586368 6586368 6553600 6553600 1", "-3 6586368 6586368 6553600 6553600",
                              "61 6586368 6586368 6553600 6553600", "5 6586368 6586368 6553599 6553600", "5 6553600 6586368 6553600 6553600" }) {
        bool refused = false;
        try { static_cast<void>(parse_case(text)); } catch (const std::invalid_argument&) { refused = true; }
        if (!refused) throw std::runtime_error(std::string("the reader took a bad case: ") + text);
    }
    std::printf("OK: the reader refuses short and long lines and cases out of range\n");
}

// Spots both rules agree on: the leaper's own subtile, well inside, well outside.
void plain_cases(Arena& arena) {
    constexpr std::uint32_t kCentre = (1000u << 16) | 0x8000u;
    const auto check = [&](std::uint32_t unit_x, bool expected) {
        if (arena.knocks({ 5, kCentre, kCentre, unit_x, kCentre }) != expected)
            throw std::runtime_error("leap knock reach at " + std::to_string(unit_x >> 16));
    };
    check(kCentre, true);
    check(kCentre + (2u << 16), true);
    check(kCentre + (9u << 16), false);
    std::printf("OK: Leap's landing knocks back on its own spot and stops well past its radius\n");
}

// A radius of 0 or less knocks back nothing, the leaper's own subtile included (FUN_0056b7e0 returns at 0x56b80d).
void no_radius_cases(Arena& arena) {
    constexpr std::uint32_t kCentre = (1000u << 16) | 0x8000u;
    for (const int radius : { 0, -1 })
        if (arena.knocks({ radius, kCentre, kCentre, kCentre, kCentre }))
            throw std::runtime_error("leap knock reach: a radius of " + std::to_string(radius) + " knocked back");
    std::printf("OK: Leap's landing with a radius of 0 or less knocks back nothing\n");
}

#include "../leap_knock_reach_cases.inc"

// The frozen replay (leap_knock_reach.py inc 1500 1): each case as game.exe's walk answered it.
void frozen_cases(Arena& arena) {
    int differ = 0;
    for (const auto& row : kLeapKnockReachCases)
        differ += int(arena.knocks({ row.radius, row.leaper_x, row.leaper_y, row.unit_x, row.unit_y }) != (row.knocked != 0));
    if (differ != 0) throw std::runtime_error("leap knock reach: " + std::to_string(differ) + " frozen cases differ from game.exe");
    std::printf("OK: %zu frozen Leap knockback reach cases match game.exe\n", std::size(kLeapKnockReachCases));
}

}  // namespace

int main(int argc, char** argv) try {
    const bool oracle = argc == 3 && std::string_view(argv[1]) == "--cases";
    if (argc != 1 && !oracle) {
        std::fputs("usage: test_leap_knock_reach [--cases CASES]\n", stderr);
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
