// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The Cube's row test (rules::cube_row_open) against game.exe's FUN_005665f0
// over a made-up table of 96 cubemain rows (every mix of enabled, ladder,
// version, min diff, class and numinputs) and 144 games, frozen from
// tools/emu/cube_row_gate.py: a ladder row is tried only when the game's
// type (+0x6a) or ladder flag (+0x74) is set. With a file of the oracle's
// `game` lines, checks those instead.

#include <case_input.hpp>
#include <cube.hpp>

#include <array>
#include <cassert>
#include <charconv>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <system_error>

namespace {

struct Case { int kind, ladder, expansion, difficulty, cls, items; std::uint64_t low; std::uint32_t high; };

constexpr Case kCases[] = {
#include "cube_row_gate_cases.inc"
};

constexpr int kRows = 96;

// Row `index` of the oracle's table (cube_row_gate.py row_fields).
d2d::rules::CubeRecipe row(int index) {
    d2d::rules::CubeRecipe recipe;
    recipe.enabled = index % 2 != 0; index /= 2;
    recipe.ladder = index % 2 != 0; index /= 2;
    recipe.version = index % 2 ? 100 : 0; index /= 2;
    recipe.min_diff = index % 3; index /= 3;
    recipe.cls = std::array{ -1, 0, 3 }[std::size_t(index % 3)]; index /= 3;
    recipe.numinputs = index % 2 ? 3 : 2;
    return recipe;
}

// A whole hex field, or a throw.
template <class Number>
Number hex_part(const std::string& text) {
    Number value{};
    const auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), value, 16);
    if (text.empty() || error != std::errc{} || end != text.data() + text.size()) throw std::runtime_error("not a hex mask: " + text);
    return value;
}

bool matches(const Case& test) {
    for (int index = 0; index < kRows; ++index) {
        const bool tried = index < 64 ? (test.low >> index & 1) != 0 : (test.high >> (index - 64) & 1) != 0;
        const bool open = d2d::rules::cube_row_open(row(index), test.difficulty, test.expansion != 0, test.cls, test.items, test.kind != 0 || test.ladder != 0);
        if (tried != open) {
            std::fprintf(stderr, "row %d, game %d %d %d %d %d %d: game.exe %d, d2d %d\n", index, test.kind, test.ladder, test.expansion, test.difficulty,
                         test.cls, test.items, int(tried), int(open));
            return false;
        }
    }
    return true;
}

}  // namespace

int main(int argc, char** argv) try {
    std::size_t count = 0;
    if (argc > 1) {
        std::ifstream file(argv[1]);
        if (!file) throw std::runtime_error("cannot read the case file");
        Case test{};
        std::string mask;
        while (d2d::test::read_case(file, test.kind, test.ladder, test.expansion, test.difficulty, test.cls, test.items, mask)) {
            if (mask.size() > 24) throw std::runtime_error("a mask past 96 bits: " + mask);
            const std::string low_part = mask.size() > 16 ? mask.substr(mask.size() - 16) : mask;
            const std::string high_part = mask.size() > 16 ? mask.substr(0, mask.size() - 16) : "0";
            test.low = hex_part<std::uint64_t>(low_part);
            test.high = hex_part<std::uint32_t>(high_part);
            if (!matches(test)) throw std::runtime_error("a game differs from game.exe");
            ++count;
        }
        if (count == 0) throw std::runtime_error("the case file has no case");
    } else {
        for (const auto& test : kCases) assert(matches(test));
        count = std::size(kCases);
    }
    std::printf("OK: %zu games' cube rows open as game.exe's\n", count);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_cube_row_gate: %s\n", error.what());
    return 1;
}
