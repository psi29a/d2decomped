// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A unit's disguise look (FUN_00645270, FUN_00645190 within) against stock
// 1.14d's own, run by tools/emu/disguise_look.py: rules::disguise_look.
// No game data needed at runtime. With a file argument (disguise_look.py's
// `game` output, or its `gen` cases) it prints each line with d2d's answer
// instead, to diff.
#include <disguise.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <optional>
#include <sstream>
#include <string>

namespace {

using namespace d2d::rules;

constexpr int kClassIn = -7;   // the class cell's value going in (disguise_look.py's CLASS_IN)

struct Head { int type, flagged, mode; };
struct Case {
    Head head;
    int states[4][4];   // held, row, gfxtype, gfxclass
    int modes[8];       // each class's MonStats2 mode bits; -1 / -2 no row
};

DisguiseLook answer(const Case& row) {
    std::array<DisguiseState, 4> states{};
    for (std::size_t slot = 0; slot < states.size(); ++slot) {
        const auto& entry = row.states[slot];
        states[slot] = { entry[0] != 0, entry[1] != 0, entry[2], entry[3] };
    }
    std::array<std::optional<std::uint32_t>, 8> class_modes{};
    for (std::size_t cls = 0; cls < class_modes.size(); ++cls)
        if (row.modes[cls] >= 0) class_modes[cls] = std::uint32_t(row.modes[cls]);
    return disguise_look({ row.head.type, kClassIn, row.head.mode }, row.head.flagged != 0, states, class_modes);
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1) {
        std::ifstream input(argv[1]);
        if (!input) {
            std::fprintf(stderr, "test_disguise_look: cannot open %s\n", argv[1]);
            return 1;
        }
        std::string line;
        int line_number = 0;
        while (std::getline(input, line)) {
            ++line_number;
            if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
            std::istringstream fields(line);
            long long id = 0;
            Case row{};
            bool read = static_cast<bool>(fields >> id >> row.head.type >> row.head.flagged >> row.head.mode);
            for (auto& entry : row.states)
                for (auto& value : entry) read = read && static_cast<bool>(fields >> value);
            for (auto& bits : row.modes) read = read && static_cast<bool>(fields >> bits);
            if (!read) {
                std::fprintf(stderr, "test_disguise_look: %s:%d: not a case line (want 28 numbers)\n", argv[1], line_number);
                return 1;
            }
            const auto got = answer(row);
            std::printf("%lld\t%d\t%d\t%d", id, row.head.type, row.head.flagged, row.head.mode);
            for (const auto& entry : row.states)
                for (const int value : entry) std::printf("\t%d", value);
            for (const int bits : row.modes) std::printf("\t%d", bits);
            std::printf("\t%d\t%d\t%d\n", got.type, got.cls, got.mode);
        }
        if (input.bad() || !input.eof()) {
            std::fprintf(stderr, "test_disguise_look: %s: read error after line %d\n", argv[1], line_number);
            return 1;
        }
        return 0;
    }

    struct Row { Case in; DisguiseLook out; };
    const Row cases[] = {
#include "disguise_look_cases.inc"
    };
    for (const auto& row : cases) {
        const auto got = answer(row.in);
        if (got != row.out)
            std::fprintf(stderr, "FAIL: type %d flagged %d mode %d: got %d %d %d, want %d %d %d\n", row.in.head.type, row.in.head.flagged, row.in.head.mode,
                         got.type, got.cls, got.mode, row.out.type, row.out.cls, row.out.mode);
        assert(got == row.out);
    }
    // The Druid's own two: Werewolf (wolf, class 430) and Werebear (bear, 431) have no DT, DD, S2 or SQ.
    constexpr std::uint32_t kWolfModes = 0xADFE;   // NU WL GH A1 A2 BL SC S1 S3 S4 KB RN (MonStats2 wolf / bear)
    assert(disguise_monster_mode(7, kWolfModes) == 4);   // A1 -> A1
    assert(disguise_monster_mode(14, kWolfModes) == 8);  // S2 -> S2, missing -> S1
    assert(disguise_monster_mode(0, kWolfModes) == 1);   // DT -> DT, missing -> NU
    assert(disguise_monster_mode(18, kWolfModes) == 1);  // SQ -> SQ, missing -> NU
    assert(disguise_monster_mode(5, std::nullopt) == 1); // no MonStats2 row: NU
    std::printf("OK: %zu disguise looks as game.exe's\n", sizeof(cases) / sizeof(cases[0]));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_disguise_look: %s\n", error.what());
    return 1;
}
