// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Who a friendly aura reaches (do 65's walk, FUN_0056b7e0 from 0x5cf224): the player's on a unit (the merc), the
// merc's on the player. `--cases FILE` is the d2d side of tools/emu/friendly_aura_reach.py: each case line
// `kind radius caster_x caster_y unit_x unit_y` (16.16 subtiles) printed with ` | ` and 1 when Fight::friendly_auras
// at the unit's spot holds the caster's aura; with no argument, the frozen replay. Made-up rows (test_data.hpp): no
// game files needed.
#include <ai/units.hpp>
#include <cues.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <loot.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>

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

// The producer's bounds (friendly_aura_reach.py parse): a coordinate's subtile 100..30000, the radius 1..60.
constexpr int kMaxRadius = 60;
constexpr std::uint32_t kLowest = 100u << 16, kHighest = (30000u << 16) | 0xffffu;
constexpr int kAura = 1;

struct ReachCase {
    int kind = 0, radius = 0;
    std::uint32_t caster_x = 0, caster_y = 0, unit_x = 0, unit_y = 0;
};

// One case line, each field in its range; throws std::invalid_argument on anything else.
ReachCase parse_case(const std::string& line) {
    ReachCase row;
    std::istringstream fields{ line };
    const bool read = d2d::test::read_in(fields, row.kind, 0, 1) && d2d::test::read_in(fields, row.radius, 1, kMaxRadius)
                   && d2d::test::read_in(fields, row.caster_x, kLowest, kHighest) && d2d::test::read_in(fields, row.caster_y, kLowest, kHighest)
                   && d2d::test::read_in(fields, row.unit_x, kLowest, kHighest) && d2d::test::read_in(fields, row.unit_y, kLowest, kHighest);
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
    const Level* where = &level;       // Loot and Fight hold the level pointer by reference
    d2d::rules::Rng random{ 7 };
    Cues cues;
    Loot loot;
    Fight fight;
    Fight::Hero hero;

    Arena() : loot{ &fixture.data, where, random, cues }, fight{ &fixture.data, where, random, loot, cues } {
        auto& aura = fixture.skill(kAura, "might");
        aura.srvdofunc = d2d::rules::ServerDoFunction::kFriendlyAura;
        aura.aura = true;
        aura.aurastate = "might";
        level.id = 2;
        cues.game_data = &fixture.data;
        fight.act_as(hero);
    }

    // Whether the caster's aura is among the friendly auras at the unit's spot.
    bool reaches(const ReachCase& row) {
        fixture.data.skills.rows[std::size_t(kAura)].aurarange.code = { { d2d::rules::Calc::Const, row.radius } };
        hero.aura = 0;
        hero.merc.reset();
        hero.merc_aura = -1;
        if (row.kind == 0) {
            hero.aura = kAura;
            hero.player.x = at(row.caster_x);
            hero.player.y = at(row.caster_y);
        } else {
            auto& merc = hero.merc.emplace();
            merc.hit_points = merc.stats.hit_points = 100;
            merc.unit.x = at(row.caster_x);
            merc.unit.y = at(row.caster_y);
            hero.merc_aura = hero.merc_ids[0] = kAura;
            hero.merc_levels[0] = 1;
        }
        return !fight.friendly_auras(at(row.unit_x), at(row.unit_y)).empty();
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
        std::printf("%d %d %u %u %u %u | %d\n", row.kind, row.radius, row.caster_x, row.caster_y, row.unit_x, row.unit_y, int(arena.reaches(row)));
    }
    if (count == 0) throw std::runtime_error("no case in the file");
    return 0;
}

// Made-up lines the reader refuses, as friendly_aura_reach.py's parse does: a field missing or one too many, a
// kind past 1, a radius of 0 or past 60, a coordinate under subtile 100.
void refused_cases() {
    for (const char* text : { "0 5 6553600 6553600 6553600", "0 5 6553600 6553600 6553600 6553600 1", "2 5 6553600 6553600 6553600 6553600",
                              "0 0 6553600 6553600 6553600 6553600", "0 61 6553600 6553600 6553600 6553600", "0 5 6553599 6553600 6553600 6553600" }) {
        bool refused = false;
        try { static_cast<void>(parse_case(text)); } catch (const std::invalid_argument&) { refused = true; }
        if (!refused) throw std::runtime_error(std::string("the reader took a bad case: ") + text);
    }
    std::printf("OK: the reader refuses short and long lines and cases out of range\n");
}

// Spots both rules agree on: the caster's own subtile, well inside, well outside.
void plain_cases(Arena& arena) {
    constexpr std::uint32_t kCentre = 1000u << 16;
    for (const int kind : { 0, 1 }) {
        const auto check = [&](std::uint32_t unit_x, std::uint32_t unit_y, bool expected) {
            if (arena.reaches({ kind, 5, kCentre, kCentre, unit_x, unit_y }) != expected)
                throw std::runtime_error("friendly aura reach: kind " + std::to_string(kind) + " at " + std::to_string(unit_x >> 16));
        };
        check(kCentre, kCentre, true);
        check(kCentre + (2u << 16), kCentre, true);
        check(kCentre + (9u << 16), kCentre, false);
    }
    std::printf("OK: a friendly aura holds its own spot and stops well past its radius\n");
}

#include "../friendly_aura_reach_cases.inc"

// The frozen replay (friendly_aura_reach.py inc 1500 1): each case as game.exe's walk answered it.
void frozen_cases(Arena& arena) {
    int differ = 0;
    for (const auto& row : kFriendlyAuraReachCases)
        differ += int(arena.reaches({ row.kind, row.radius, row.caster_x, row.caster_y, row.unit_x, row.unit_y }) != (row.walked != 0));
    if (differ != 0) throw std::runtime_error("friendly aura reach: " + std::to_string(differ) + " frozen cases differ from game.exe");
    std::printf("OK: %zu frozen friendly aura reach cases match game.exe\n", std::size(kFriendlyAuraReachCases));
}

}  // namespace

int main(int argc, char** argv) try {
    const bool oracle = argc == 3 && std::string_view(argv[1]) == "--cases";
    if (argc != 1 && !oracle) {
        std::fputs("usage: test_friendly_aura_reach [--cases CASES]\n", stderr);
        return 2;
    }
    Arena arena;
    if (oracle) return oracle_cases(arena, argv[2]);
    refused_cases();
    plain_cases(arena);
    frozen_cases(arena);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
