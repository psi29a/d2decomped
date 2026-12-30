// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Which corpse Fenris and the cycle vines see (FUN_005d2f80 from 0x5ed5c0 and 0x5ec9cb): Fight::pet_corpse.
// `--cases FILE` is the d2d side of tools/emu/pet_corpse_reach.py: each case line `kind value pet_x pet_y owner_x
// owner_y corpse_x corpse_y` (kind 0 Fenris, 1 a cycle vine whose Skill1 aurarange is `value`; 16.16 subtiles) printed
// with ` | ` and 1 when the pet sees the corpse; with no argument, the frozen replay. Made-up rows (test_data.hpp):
// no game files needed.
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
#include <utility>

using namespace d2d::game;

namespace {

// The producer's bounds (pet_corpse_reach.py parse): the kind 0..1, the vine's calc -3..60 (0 for Fenris), a
// coordinate's subtile 100..3000.
constexpr int kFenris = 0, kVine = 1;
constexpr int kMinValue = -3, kMaxValue = 60;
constexpr std::uint32_t kLowest = 100u << 16, kHighest = (3000u << 16) | 0xffffu;
constexpr int kCorpseType = 0, kFenrisType = 1, kVineType = 2;
constexpr int kCycleOfLife = 1, kCorpseCycler = 2;
// The summoning skill's calc1 (Cycle of Life's par3 * (lvl - 1) is 50 or more from a vine level of 3).
constexpr int kSummonCalc = 50;
constexpr int kMapCells = 610;

struct ReachCase {
    int kind = 0, value = 0;
    std::uint32_t pet_x = 0, pet_y = 0, owner_x = 0, owner_y = 0, corpse_x = 0, corpse_y = 0;
};

// One case line, each field in its range; throws std::invalid_argument on anything else.
ReachCase parse_case(const std::string& line) {
    ReachCase row;
    std::istringstream fields{ line };
    const bool read = d2d::test::read_in(fields, row.kind, kFenris, kVine) && d2d::test::read_in(fields, row.value, kMinValue, kMaxValue)
                   && d2d::test::read_in(fields, row.pet_x, kLowest, kHighest) && d2d::test::read_in(fields, row.pet_y, kLowest, kHighest)
                   && d2d::test::read_in(fields, row.owner_x, kLowest, kHighest) && d2d::test::read_in(fields, row.owner_y, kLowest, kHighest)
                   && d2d::test::read_in(fields, row.corpse_x, kLowest, kHighest) && d2d::test::read_in(fields, row.corpse_y, kLowest, kHighest);
    if (!read || !(fields >> std::ws).eof() || (row.kind == kFenris && row.value != 0)) throw std::invalid_argument("a case out of range: " + line);
    return row;
}

Fine at(std::uint32_t raw) {
    Fine fine;
    fine.raw = raw;
    return fine;
}

d2d::rules::Calc constant(int value) {
    d2d::rules::Calc calc;
    calc.code = { { d2d::rules::Calc::Const, value } };
    return calc;
}

struct Arena {
    d2d::test::TestData fixture;
    Level level;
    World world{ &fixture.data, -1, -1 };

    Arena() {
        fixture.monster(kCorpseType, "zombie");
        fixture.monster(kFenrisType, "fenris").ai_name = "DruidWolf";
        auto& vine = fixture.monster(kVineType, "cycleoflife");
        vine.ai_name = "CycleOfLife";
        vine.skill[0] = "CorpseCycler";
        static_cast<void>(fixture.skill(kCycleOfLife, "Cycle of Life"));
        static_cast<void>(fixture.skill(kCorpseCycler, "CorpseCycler"));
        fixture.data.skills.rows[std::size_t(kCycleOfLife)].calc[0] = constant(kSummonCalc);
        level.id = 2;
        level.ds1 = d2d::ds1::Map(kMapCells, kMapCells, 1, 1);
        level.walk.assign(std::size_t(kMapCells * 5) * std::size_t(kMapCells * 5), 0);
        world.level = &level;
        world.fight.enter(&level);
        auto& corpse = world.fight.monsters.emplace_back();
        corpse.type = kCorpseType;
        corpse.id = 4;
        corpse.mode = "DD";
        corpse.stats.hit_points = 100;
        corpse.hit_points = 0;
    }

    // Whether the pet's corpse search sees the corpse.
    bool sees(const ReachCase& row) {
        fixture.data.skills.rows[std::size_t(kCorpseCycler)].aurarange = constant(row.value);
        auto& corpse = world.fight.monsters.front();
        corpse.unit.x = at(row.corpse_x);
        corpse.unit.y = at(row.corpse_y);
        world.actor->player.x = at(row.owner_x);
        world.actor->player.y = at(row.owner_y);
        Fight::Pet pet;
        pet.monster.type = row.kind == kFenris ? kFenrisType : kVineType;
        pet.monster.id = 40;
        pet.monster.stats.level = 10;
        pet.monster.unit.x = at(row.pet_x);
        pet.monster.unit.y = at(row.pet_y);
        pet.skill = row.kind == kFenris ? 0 : kCycleOfLife;
        pet.level = 1;
        pet.where = &level;
        return world.fight.pet_corpse(pet) == 0;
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
        std::printf("%d %d %u %u %u %u %u %u | %d\n", row.kind, row.value, row.pet_x, row.pet_y, row.owner_x, row.owner_y, row.corpse_x, row.corpse_y,
                    int(arena.sees(row)));
    }
    if (count == 0) throw std::runtime_error("no case in the file");
    return 0;
}

// Made-up lines the reader refuses, as pet_corpse_reach.py's parse does: a field missing or one too many, a kind
// of 2, a calc past 60 or under -3, Fenris with a calc, a coordinate under subtile 100.
void refused_cases() {
    for (const char* text : { "0 0 6586368 6586368 6586368 6586368 6586368", "0 0 6586368 6586368 6586368 6586368 6586368 6586368 1",
                              "2 0 6586368 6586368 6586368 6586368 6586368 6586368", "1 61 6586368 6586368 6586368 6586368 6586368 6586368",
                              "1 -4 6586368 6586368 6586368 6586368 6586368 6586368", "0 10 6586368 6586368 6586368 6586368 6586368 6586368",
                              "0 0 6586368 6586368 6586368 6586368 6553599 6586368" }) {
        bool refused = false;
        try { static_cast<void>(parse_case(text)); } catch (const std::invalid_argument&) { refused = true; }
        if (!refused) throw std::runtime_error(std::string("the reader took a bad case: ") + text);
    }
    std::printf("OK: the reader refuses short and long lines and cases out of range\n");
}

// Spots both rules agree on: the corpse on the pet's own subtile with the owner there too, and far from both.
void plain_cases(Arena& arena) {
    constexpr std::uint32_t kCentre = (1000u << 16) | 0x8000u;
    for (const int kind : { kFenris, kVine }) {
        const int value = kind == kFenris ? 0 : 10;
        if (!arena.sees({ kind, value, kCentre, kCentre, kCentre, kCentre, kCentre, kCentre }))
            throw std::runtime_error("pet corpse reach: kind " + std::to_string(kind) + " missed a corpse on its own subtile");
        if (arena.sees({ kind, value, kCentre, kCentre, kCentre, kCentre, kCentre + (60u << 16), kCentre }))
            throw std::runtime_error("pet corpse reach: kind " + std::to_string(kind) + " saw a corpse 60 subtiles off");
    }
    std::printf("OK: Fenris and a cycle vine see a corpse at their feet and none far off\n");
}

// The pet's own subtile is the centre, not its owner's: a corpse at the owner's feet 30 subtiles off is not seen,
// one 10 off the pet with the owner 30 away is (0x5ed5c3 / 0x5ec9dc: EDX the pet).
void centre_cases(Arena& arena) {
    constexpr std::uint32_t kCentre = (1000u << 16) | 0x8000u, kAway = kCentre + (30u << 16);
    for (const int kind : { kFenris, kVine }) {
        const int value = kind == kFenris ? 0 : 10;
        if (arena.sees({ kind, value, kCentre, kCentre, kAway, kCentre, kAway, kCentre }))
            throw std::runtime_error("pet corpse reach: kind " + std::to_string(kind) + " saw a corpse at its owner's feet");
        if (!arena.sees({ kind, value, kCentre, kCentre, kAway, kCentre, kCentre, kCentre + (10u << 16) }))
            throw std::runtime_error("pet corpse reach: kind " + std::to_string(kind) + " missed a corpse 10 off itself");
    }
    std::printf("OK: Fenris and a cycle vine search round themselves, not their owner\n");
}

// A vine's calc of 5 or less searches 5 round it (0x5eca10), so never a radius of 0 or less; 50 or more searches 50.
void held_cases(Arena& arena) {
    constexpr std::uint32_t kCentre = (1000u << 16) | 0x8000u;
    for (const auto& [value, radius] : { std::pair{ -3, 5 }, std::pair{ 0, 5 }, std::pair{ 5, 5 }, std::pair{ 50, 50 }, std::pair{ 60, 50 } }) {
        const auto at_x = [&](int off) { return kCentre + (std::uint32_t(off) << 16); };
        if (!arena.sees({ kVine, value, kCentre, kCentre, kCentre, kCentre, at_x(radius), kCentre })
            || arena.sees({ kVine, value, kCentre, kCentre, kCentre, kCentre, at_x(radius + 1), kCentre }))
            throw std::runtime_error("pet corpse reach: a vine's calc of " + std::to_string(value) + " didn't search " + std::to_string(radius));
    }
    std::printf("OK: a cycle vine's calc is held to 5..50\n");
}

#include "../pet_corpse_reach_cases.inc"

// The frozen replay (pet_corpse_reach.py inc 1500 1): each case as game.exe's search answered it.
void frozen_cases(Arena& arena) {
    int differ = 0;
    for (const auto& row : kPetCorpseReachCases)
        differ += int(arena.sees({ row.kind, row.value, row.pet_x, row.pet_y, row.owner_x, row.owner_y, row.corpse_x, row.corpse_y }) != (row.found != 0));
    if (differ != 0) throw std::runtime_error("pet corpse reach: " + std::to_string(differ) + " frozen cases differ from game.exe");
    std::printf("OK: %zu frozen pet corpse reach cases match game.exe\n", std::size(kPetCorpseReachCases));
}

}  // namespace

int main(int argc, char** argv) try {
    const bool oracle = argc == 3 && std::string_view(argv[1]) == "--cases";
    if (argc != 1 && !oracle) {
        std::fputs("usage: test_pet_corpse_reach [--cases CASES]\n", stderr);
        return 2;
    }
    Arena arena;
    if (oracle) return oracle_cases(arena, argv[2]);
    refused_cases();
    plain_cases(arena);
    centre_cases(arena);
    held_cases(arena);
    frozen_cases(arena);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
