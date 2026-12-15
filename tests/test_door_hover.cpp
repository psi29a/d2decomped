// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A door under the cursor: the client's C->S 0x3d send (FUN_00466de0's door
// branch, rules::door_hover_sends), the host's range gate (FUN_00548ef0,
// rules::in_square_reach) and its toggle (FUN_005845d0, rules::door_hover_mode)
// against stock game.exe's answers (tools/emu/door_hover.py, frozen in
// door_hover_cases.inc). With a file argument (door_hover.py's `gen` cases) it
// prints the lines `door_hover.py game` prints, to diff.

#include <case_input.hpp>
#include <shrines.hpp>

#include <array>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>

namespace {

// kind (0 send, 1 reach, 2 toggle), six inputs (unused ones 0), game.exe's two answers (the second 0 unless send).
using Row = std::array<std::uint32_t, 9>;
constexpr Row kCases[] = {
#include "door_hover_cases.inc"
};

// The line door_hover.py prints for a case.
std::string answer(const Row& row) {
    if (row[0] == 0) {   // door, mode, now, last
        std::uint32_t last = row[4];
        const bool sent = d2d::rules::door_hover_sends(row[1] != 0, static_cast<int>(row[2]), row[3], last);
        return "send " + std::to_string(int(sent)) + " " + std::to_string(last);
    }
    if (row[0] == 1)     // the unit's type (both of FUN_00548ef0's place reads give the same x / y here), x, y, target x, y, range
        return "reach " + std::to_string(int(!d2d::rules::in_square_reach(row[2], row[3], row[4], row[5], static_cast<std::int32_t>(row[6]))));
    // mode, FUN_0064d800's answer (read as a short)
    return "toggle " + std::to_string(d2d::rules::door_hover_mode(static_cast<int>(row[1]), static_cast<std::int16_t>(row[2] & 0xffffu) != 0));
}

// game.exe's line for a frozen row.
std::string expected(const Row& row) {
    static constexpr std::array<const char*, 3> kNames{ "send ", "reach ", "toggle " };
    std::string line = kNames.at(row[0]);
    if (row[0] == 0) return line + std::to_string(row[7]) + " " + std::to_string(row[8]);
    if (row[0] == 2) return line + std::to_string(static_cast<std::int32_t>(row[7]));
    return line + std::to_string(row[7]);
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc == 2) {
        std::ifstream file(argv[1]);
        if (!file) throw std::runtime_error(std::string("can't read ") + argv[1]);
        // Each line: its kind's name, then exactly its fields (send 4, reach 6, toggle 2); anything else throws.
        for (std::string text; std::getline(file, text);) {
            if (text.find_first_not_of(" \t\r") == std::string::npos) continue;
            std::istringstream fields(text);
            std::string name;
            fields >> name;
            std::string rest;
            std::getline(fields, rest);
            std::istringstream values(rest);
            Row row{};
            bool read = false;
            if (name == "send") {
                read = d2d::test::read_case(values, row[1], row[2], row[3], row[4]);
            } else if (name == "reach") {
                row[0] = 1;
                read = d2d::test::read_case(values, row[1], row[2], row[3], row[4], row[5], row[6]);
            } else if (name == "toggle") {
                row[0] = 2;
                read = d2d::test::read_case(values, row[1], row[2]);
            }
            if (!read) throw std::invalid_argument("a malformed case line: " + text);
            std::cout << answer(row) << '\n';
        }
        return 0;
    }
    int bad = 0;
    std::array<int, 3> counts{};
    for (const Row& row : kCases) {
        ++counts.at(row[0]);
        if (const auto got = answer(row), want = expected(row); got != want && bad++ < 5)
            std::fprintf(stderr, "case %u %u %u %u %u %u %u: d2d '%s', game.exe '%s'\n", row[0], row[1], row[2], row[3], row[4], row[5], row[6], got.c_str(), want.c_str());
    }
    std::printf("%zu cases (%d send, %d reach, %d toggle), %d differ\n", std::size(kCases), counts[0], counts[1], counts[2], bad);
    return bad == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_door_hover: %s\n", error.what());
    return 1;
}
