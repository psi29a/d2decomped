// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Who Whirlwind's pass finds (do 76's pick, FUN_0056bd10 from 0x5d969f, radius 5): the units round the whirler.
// `--cases FILE` is the d2d side of tools/emu/whirlwind_reach.py: each case line `whirler_x whirler_y unit_x
// unit_y` (16.16 subtiles) printed with ` | ` and 1 when Fight::move_event's first pass aims at the monster; with
// no argument, the frozen replay. Made-up rows (test_data.hpp): no game files needed.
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
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>

using namespace d2d::game;

namespace {

// The producer's bounds (whirlwind_reach.py parse): a coordinate's subtile 100..3000, the whirler's place in its
// subtile 0x100..0xff00.
constexpr std::uint32_t kLowest = 100u << 16, kHighest = (3000u << 16) | 0xffffu;
constexpr std::uint32_t kWhirlerFractionLow = 0x100u, kWhirlerFractionHigh = 0xff00u;
constexpr int kWhirlwind = 1, kMonsterType = 1;
constexpr int kMapCells = 610;
constexpr std::uint32_t kPassMs = 1000;

struct ReachCase {
    std::uint32_t whirler_x = 0, whirler_y = 0, unit_x = 0, unit_y = 0;
};

// One case line, each field in its range; throws std::invalid_argument on anything else.
ReachCase parse_case(const std::string& line) {
    ReachCase row;
    std::istringstream fields{ line };
    const bool read = d2d::test::read_in(fields, row.whirler_x, kLowest, kHighest) && d2d::test::read_in(fields, row.whirler_y, kLowest, kHighest)
                   && d2d::test::read_in(fields, row.unit_x, kLowest, kHighest) && d2d::test::read_in(fields, row.unit_y, kLowest, kHighest);
    const auto whirler_fraction = [](std::uint32_t raw) { return (raw & 0xffffu) >= kWhirlerFractionLow && (raw & 0xffffu) <= kWhirlerFractionHigh; };
    if (!read || !(fields >> std::ws).eof() || !whirler_fraction(row.whirler_x) || !whirler_fraction(row.whirler_y))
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
        fixture.monster(kMonsterType, "zombie");
        auto& whirlwind = fixture.skill(kWhirlwind, "Whirlwind");
        whirlwind.srvdofunc = d2d::rules::ServerDoFunction::kWhirlwind;
        level.id = 2;
        level.ds1 = d2d::ds1::Map(kMapCells, kMapCells, 1, 1);
        level.walk.assign(std::size_t(kMapCells * 5) * std::size_t(kMapCells * 5), 0);
        world.level = &level;
        world.fight.enter(&level);
        auto& monster = world.fight.monsters.emplace_back();
        monster.type = kMonsterType;
        monster.id = 500;
        monster.stats.hit_points = monster.hit_points = 1 << 20;
    }

    // Whether a whirl's first pass at the whirler's spot aims at the monster.
    bool finds(const ReachCase& row) {
        auto& monster = world.fight.monsters.front();
        monster.mode = "NU";
        monster.unit.x = at(row.unit_x);
        monster.unit.y = at(row.unit_y);
        auto& actor = *world.actor;
        actor.player.x = at(row.whirler_x);
        actor.player.y = at(row.whirler_y);
        actor.attack_mon = actor.attack_player = -1;
        actor.whirl_begun = actor.whirl_left = false;
        actor.whirl_next = 0;
        world.fight.move_event(fixture.data.skills.rows[std::size_t(kWhirlwind)], kPassMs);
        if (!actor.whirl_begun) throw std::runtime_error("the pass didn't run");
        return actor.attack_mon == 0;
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
        std::printf("%u %u %u %u | %d\n", row.whirler_x, row.whirler_y, row.unit_x, row.unit_y, int(arena.finds(row)));
    }
    if (count == 0) throw std::runtime_error("no case in the file");
    return 0;
}

// Made-up lines the reader refuses, as whirlwind_reach.py's parse does: a field missing or one too many, a
// coordinate under subtile 100, a whirler on its subtile's edge.
void refused_cases() {
    for (const char* text : { "6586368 6586368 6553600", "6586368 6586368 6553600 6553600 1", "6586368 6586368 6553599 6553600",
                              "6553600 6586368 6553600 6553600" }) {
        bool refused = false;
        try { static_cast<void>(parse_case(text)); } catch (const std::invalid_argument&) { refused = true; }
        if (!refused) throw std::runtime_error(std::string("the reader took a bad case: ") + text);
    }
    std::printf("OK: the reader refuses short and long lines and cases out of range\n");
}

// The rim by whole subtiles: (3, 4) away is on the radius (25), (4, 4) past it, and the whirler's place inside its
// subtile plays no part (FUN_0056b7e0 reads the path's high words, 0x56b957).
void rim_cases(Arena& arena) {
    constexpr std::uint32_t kCentre = 1000u << 16;
    const auto check = [&](std::uint32_t whirler_fraction, int dx, int dy, bool expected) {
        const std::uint32_t whirler = kCentre | whirler_fraction;
        const auto unit_x = std::uint32_t(int(kCentre >> 16) + dx) << 16, unit_y = (std::uint32_t(int(kCentre >> 16) + dy) << 16) | 0xffffu;
        if (arena.finds({ whirler, whirler, unit_x, unit_y }) != expected)
            throw std::runtime_error("whirlwind reach at " + std::to_string(dx) + ", " + std::to_string(dy));
    };
    for (const std::uint32_t fraction : { 0x100u, 0xff00u }) {
        check(fraction, 0, 0, true);
        check(fraction, 3, 4, true);
        check(fraction, -5, 0, true);
        check(fraction, 4, 4, false);
        check(fraction, 0, 6, false);
    }
    std::printf("OK: Whirlwind finds on its 5-subtile rim and not past it, wherever the whirler stands in its subtile\n");
}

#include "../whirlwind_reach_cases.inc"

// The frozen replay (whirlwind_reach.py inc 1500 1): each case as game.exe's pick answered it.
void frozen_cases(Arena& arena) {
    int differ = 0;
    for (const auto& row : kWhirlwindReachCases)
        differ += int(arena.finds({ row.whirler_x, row.whirler_y, row.unit_x, row.unit_y }) != (row.found != 0));
    if (differ != 0) throw std::runtime_error("whirlwind reach: " + std::to_string(differ) + " frozen cases differ from game.exe");
    std::printf("OK: %zu frozen Whirlwind reach cases match game.exe\n", std::size(kWhirlwindReachCases));
}

}  // namespace

int main(int argc, char** argv) try {
    const bool oracle = argc == 3 && std::string_view(argv[1]) == "--cases";
    if (argc != 1 && !oracle) {
        std::fputs("usage: test_whirlwind_reach [--cases CASES]\n", stderr);
        return 2;
    }
    Arena arena;
    if (oracle) return oracle_cases(arena, argv[2]);
    refused_cases();
    rim_cases(arena);
    frozen_cases(arena);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
