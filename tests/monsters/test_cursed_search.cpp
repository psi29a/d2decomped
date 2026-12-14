// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The AI driver's target search (FUN_005b1650: game::search_type, rules::search_missed) for a monster on a special
// AI. `--cursed-search` is the d2d side of tools/emu/cursed_search.py: it reads its cases (`row name special other
// found nearest hit walk door`) and prints each with `| searched thinks target act`: whether the search ran, whether
// the think runs after it, whether it found a target, and a miss's act (`standN`, `wander5`, `drop+think20`, `-`).
// No game data. Without arguments, fixed cases.

#include <ai.hpp>
#include <case_input.hpp>
#include <monsters.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

namespace {

// A case (tools/emu/cursed_search.py): the MonAI row's name, the AI control's special, on its other think, then what
// the search meets: a target, the nearest player's distance, just hit, a WL mode, collision bit 0x40 under it.
struct Case {
    std::string name;
    int special = 0, other = 0, found = 0, nearest = 0, hit = 0, walk = 0, door = 0;
};
// The search ran, the think runs after it, a target found, the miss's act.
struct After {
    int searched = 0, thinks = 0, target = 0;
    std::string act;
    bool operator==(const After&) const = default;
};

// The search step as game::think runs it.
After run(const Case& input) {
    const int type = d2d::game::search_type(input.name, input.special);
    const bool searched = type != 0, found = searched && input.found != 0;
    if (found || type == 0 || type == 2) return { searched ? 1 : 0, 1, found ? 1 : 0, "-" };
    const auto miss = d2d::rules::search_missed(type, input.walk != 0, input.hit != 0, input.door != 0, input.nearest);
    const std::string act = miss.wander ? "wander5" : miss.mode_kept ? "drop+think" + std::to_string(miss.stand) : "stand" + std::to_string(miss.stand);
    return { 1, type == 5 ? 1 : 0, 0, act };
}

bool read_case(const std::string& line, Case& out) {
    std::istringstream fields(line);
    int row = 0;
    if (!d2d::test::read_in(fields, row, 0, 0x93) || !(fields >> out.name)) return false;
    const bool ok = d2d::test::read_in(fields, out.special, 0, 17) && d2d::test::read_in(fields, out.other, 0, 1)
                    && d2d::test::read_in(fields, out.found, 0, 1) && d2d::test::read_in(fields, out.nearest, 0, 0x7fffffff)
                    && d2d::test::read_in(fields, out.hit, 0, 1) && d2d::test::read_in(fields, out.walk, 0, 1)
                    && d2d::test::read_in(fields, out.door, 0, 1);
    return ok && (fields >> std::ws).eof();
}

// --cursed-search: reads cursed_search.py's cases and prints each with the search step's outcome.
int search_cases() {
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        Case input;
        if (!read_case(line, input)) {
            std::fprintf(stderr, "malformed case: %s\n", line.c_str());
            return 1;
        }
        const After after = run(input);
        std::printf("%s | %d %d %d %s\n", line.c_str(), after.searched, after.thinks, after.target, after.act.c_str());
    }
    return 0;
}

// game.exe's answers (tools/emu/cursed_search.py inc): the case, then the search step's outcome.
struct FrozenCase { Case input; After after; };

const std::vector<FrozenCase> kFrozen = {
#include "../cursed_search_cases.inc"
};

// The fixed cases, on a monster's own special 0: a Zombie (type 1) that finds no one stands by the nearest player's
// distance and skips its think; a SandMaggot (type 4) thinks again 20 frames on; a FrogDemon (type 5) also thinks;
// Taunt's special 12 on its own think searches for no one (row 12, type 0) and thinks. On a special AI the special's
// row counts (FUN_005b15d0(ctrl[0])): a FrogDemon under Dim Vision misses as type 1 (stands, no think), a SandMaggot
// just hit under Terror wanders, a BatDemon Taunt left on its other think runs that think with no search.
int checks() {
    const After zombie = run({ .name = "Zombie", .special = 0, .nearest = 30, .walk = 1 });
    const After maggot = run({ .name = "SandMaggot", .special = 0, .nearest = 30, .hit = 1, .walk = 1 });
    const After frog = run({ .name = "FrogDemon", .special = 0, .nearest = 10, .walk = 1 });
    const After found = run({ .name = "FrogDemon", .special = 0, .found = 1, .nearest = 10, .walk = 1 });
    const After taunted = run({ .name = "Zombie", .special = 12, .nearest = 10, .walk = 1 });
    assert((zombie == After{ 1, 0, 0, "stand20" }));
    assert((maggot == After{ 1, 0, 0, "drop+think20" }));
    assert((frog == After{ 1, 1, 0, "drop+think20" }));
    assert((found == After{ 1, 1, 1, "-" }));
    assert((taunted == After{ 0, 1, 0, "-" }));
    const After dim = run({ .name = "FrogDemon", .special = 10, .nearest = 30, .walk = 1 });
    const After terror = run({ .name = "SandMaggot", .special = 11, .nearest = 30, .hit = 1, .walk = 1 });
    const After other = run({ .name = "BatDemon", .special = 12, .other = 1, .nearest = 30, .walk = 1 });
    assert((dim == After{ 1, 0, 0, "stand20" }));
    assert((terror == After{ 1, 0, 0, "wander5" }));
    assert((other == After{ 0, 1, 0, "-" }));
    for (const auto& [input, after] : kFrozen) {
        const After got = run(input);
        if (got != after) std::fprintf(stderr, "frozen case %s %d: got %d %d %d %s\n", input.name.c_str(), input.special, got.searched, got.thinks, got.target, got.act.c_str());
        assert(got == after);
    }
    assert(kFrozen.size() >= 100);
    std::puts("ok");
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc == 2 && std::string(argv[1]) == "--cursed-search") return search_cases();
    if (argc != 1) {
        std::fprintf(stderr, "usage: test_cursed_search [--cursed-search < cases]\n");
        return 2;
    }
    return checks();
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_cursed_search: %s\n", error.what());
    return 1;
}
