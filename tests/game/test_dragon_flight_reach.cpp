// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// How far Dragon Flight reaches (start 12, FUN_005c9030; do 52, FUN_005d7850): whether the cast starts at a
// monster, then whether its flight goes once the monster has moved. `--cases FILE` is the d2d side of
// tools/emu/dragon_flight_reach.py: each case line `range caster_x caster_y start_x start_y flight_x flight_y`
// (16.16 subtiles) printed with ` | ` and `started flew` (Fight::cast_missile, then Fight::spot on the flight's
// event); with no argument, the checks below and the frozen replay. Made-up rows (test_data.hpp): no game files needed.
#include <ai/units.hpp>
#include <character.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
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
#include <utility>

using namespace d2d::game;

namespace {

// The producer's bounds (dragon_flight_reach.py parse): the range -2..60, a coordinate's subtile 100..3000.
constexpr int kMinRadius = -2, kMaxRadius = 60;
constexpr std::uint32_t kLowest = 100u << 16, kHighest = (3000u << 16) | 0xffffu;
constexpr int kZombie = 1, kDragonFlightId = 275;
constexpr int kMapCells = 610;
constexpr std::uint32_t kNowMs = 400'000;

struct ReachCase {
    int radius = 0;
    std::uint32_t caster_x = 0, caster_y = 0, start_x = 0, start_y = 0, flight_x = 0, flight_y = 0;
};

// One case line, each field in its range; throws std::invalid_argument on anything else.
ReachCase parse_case(const std::string& line) {
    ReachCase row;
    std::istringstream fields{ line };
    const bool read = d2d::test::read_in(fields, row.radius, kMinRadius, kMaxRadius)
                   && d2d::test::read_in(fields, row.caster_x, kLowest, kHighest) && d2d::test::read_in(fields, row.caster_y, kLowest, kHighest)
                   && d2d::test::read_in(fields, row.start_x, kLowest, kHighest) && d2d::test::read_in(fields, row.start_y, kLowest, kHighest)
                   && d2d::test::read_in(fields, row.flight_x, kLowest, kHighest) && d2d::test::read_in(fields, row.flight_y, kLowest, kHighest);
    if (!read || !(fields >> std::ws).eof()) throw std::invalid_argument("a case out of range: " + line);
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
    Character hero;

    Arena() {
        auto& skill = fixture.skill(kDragonFlightId, "Dragon Flight");
        skill.srvstfunc = d2d::rules::ServerStartFunction::kUnitInReach;   // Skills.txt srvstfunc 12, FUN_005c9030
        skill.srvdofunc = d2d::rules::ServerDoFunction::kDragonFlight;
        skill.anim = "SC";
        fixture.monster(kZombie, "zombie1");
        level.id = 2;                                       // Blood Moor (not town), Teleport 1
        level.ds1 = d2d::ds1::Map(kMapCells, kMapCells, 1, 1);
        level.walk.assign(std::size_t(kMapCells * 5) * std::size_t(kMapCells * 5), 0);
        hero.character_class = d2d::d2s::kAssassin;
        hero.name = "Assassin";
        hero.stats.values[d2d::d2s::kLevel] = 30;
        hero.stats.values[d2d::d2s::kMana] = 100 << 8;
    }

    // Whether the cast starts at the monster on its start spot, and whether, moved to its flight spot, the
    // flight's event (flight_part 1: an even row, FUN_005d7850) flies there.
    std::pair<bool, bool> cast(const ReachCase& row) {
        fixture.data.skills.rows[kDragonFlightId].aurarange.code = { { d2d::rules::Calc::Const, row.radius } };
        World world(&fixture.data, -1, -1);
        world.enter(hero);
        world.level = &level;
        auto& fight = world.fight;
        fight.enter(&level);
        fight.skill_level = [](int) { return 1; };
        fight.skill_base = fight.skill_level;
        auto& actor = *world.actor;
        actor.player.x = at(row.caster_x);
        actor.player.y = at(row.caster_y);
        auto& foe = fight.monsters.emplace_back();
        foe.type = kZombie;
        foe.id = 901;
        foe.stats.hit_points = foe.hit_points = 100;
        foe.mode = "NU";
        foe.unit.x = at(row.start_x);
        foe.unit.y = at(row.start_y);
        actor.attack_mon = 0;
        const bool started = fight.cast_missile(kDragonFlightId, foe.unit.x, foe.unit.y, kNowMs);
        if (!started) return { false, false };
        foe.unit.x = at(row.flight_x);
        foe.unit.y = at(row.flight_y);
        actor.reassigned = false;
        fight.flight_part = 1;
        fight.spot(fixture.data.skills.rows[kDragonFlightId], kNowMs);
        fight.flight_part = 3;
        return { true, actor.reassigned };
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
        const auto [started, flew] = arena.cast(row);
        std::printf("%d %u %u %u %u %u %u | %d %d\n", row.radius, row.caster_x, row.caster_y, row.start_x, row.start_y, row.flight_x,
                    row.flight_y, int(started), int(flew));
    }
    if (count == 0) throw std::runtime_error("no case in the file");
    return 0;
}

// Made-up lines the reader refuses, as dragon_flight_reach.py's parse does: a field missing or one too many, a
// range under -2 or past 60, a coordinate under subtile 100 or past 3000.
void refused_cases() {
    for (const char* text : { "5 65536000 65536000 65536000 65536000 65536000", "5 65536000 65536000 65536000 65536000 65536000 65536000 1",
                              "-3 65536000 65536000 65536000 65536000 65536000 65536000", "61 65536000 65536000 65536000 65536000 65536000 65536000",
                              "5 6553599 65536000 65536000 65536000 65536000 65536000", "5 65536000 65536000 196673536 65536000 65536000 65536000" }) {
        bool refused = false;
        try { static_cast<void>(parse_case(text)); } catch (const std::invalid_argument&) { refused = true; }
        if (!refused) throw std::runtime_error(std::string("the reader took a bad case: ") + text);
    }
    std::printf("OK: the reader refuses short and long lines and cases out of range\n");
}

// Spots both rules agree on: a monster well inside the range, still or a little moved, starts and flies.
void plain_cases(Arena& arena) {
    constexpr std::uint32_t kCentre = (1000u << 16) | 0x8000u;
    const auto check = [&](std::uint32_t start_x, std::uint32_t flight_x) {
        if (arena.cast({ 20, kCentre, kCentre, start_x, kCentre, flight_x, kCentre }) != std::pair{ true, true })
            throw std::runtime_error("Dragon Flight at " + std::to_string(start_x >> 16));
    };
    check(kCentre + (3u << 16), kCentre + (3u << 16));
    check(kCentre + (5u << 16), kCentre + (8u << 16));
    std::printf("OK: Dragon Flight starts at a monster well inside its range and flies to it\n");
}

// A range of 0 or less (FUN_005c9030 squares it, 0x5c908b): 0 takes the caster's own subtile alone, -1 one
// subtile off as 1 does; and a monster that walks off past the range before the flight still draws it.
void range_edges(Arena& arena) {
    constexpr std::uint32_t kCentre = (1000u << 16) | 0x8000u, kOne = 1u << 16;
    const auto cast = [&](int radius, std::uint32_t start_x, std::uint32_t flight_x) {
        return arena.cast({ radius, kCentre, kCentre, start_x, kCentre, flight_x, kCentre });
    };
    if (cast(0, kCentre, kCentre) != std::pair{ true, true } || cast(0, kCentre + kOne, kCentre + kOne) != std::pair{ false, false })
        throw std::runtime_error("Dragon Flight at a range of 0");
    if (cast(-1, kCentre + kOne, kCentre + kOne) != std::pair{ true, true } || cast(-1, kCentre + 2 * kOne, kCentre + 2 * kOne) != std::pair{ false, false })
        throw std::runtime_error("Dragon Flight at a range of -1");
    if (cast(5, kCentre + 5 * kOne, kCentre + 12 * kOne) != std::pair{ true, true })
        throw std::runtime_error("Dragon Flight's flight after its target walked off");
    std::printf("OK: Dragon Flight's range squared at the start alone, 0 its own subtile, -1 as 1\n");
}

#include "../dragon_flight_reach_cases.inc"

// The frozen replay (dragon_flight_reach.py inc 1500 1): each case as game.exe's start and flight answered it.
void frozen_cases(Arena& arena) {
    int differ = 0;
    for (const auto& row : kDragonFlightReachCases) {
        const auto [started, flew] = arena.cast({ row.radius, row.caster_x, row.caster_y, row.start_x, row.start_y, row.flight_x, row.flight_y });
        differ += int(started != (row.started != 0) || flew != (row.flew != 0));
    }
    if (differ != 0) throw std::runtime_error("Dragon Flight reach: " + std::to_string(differ) + " frozen cases differ from game.exe");
    std::printf("OK: %zu frozen Dragon Flight reach cases match game.exe\n", std::size(kDragonFlightReachCases));
}

}  // namespace

int main(int argc, char** argv) try {
    const bool oracle = argc == 3 && std::string_view(argv[1]) == "--cases";
    if (argc != 1 && !oracle) {
        std::fputs("usage: test_dragon_flight_reach [--cases CASES]\n", stderr);
        return 2;
    }
    Arena arena;
    if (oracle) return oracle_cases(arena, argv[2]);
    refused_cases();
    plain_cases(arena);
    range_edges(arena);
    frozen_cases(arena);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_dragon_flight_reach: %s\n", error.what());
    return 1;
}
