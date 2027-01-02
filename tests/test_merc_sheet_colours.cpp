// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Hireling screen value colours (FUN_0048a990) against game.exe's own code
// (tools/emu/merc_sheet_colours.py). No game data.
//   test_merc_sheet_colours CASES   d2d's answers, to diff with the oracle's
#include <case_input.hpp>
#include <combat.hpp>
#include <merc_sheet.hpp>
#include <skills.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <istream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>

using namespace d2d::rules;

namespace {

struct Case {
    std::string_view input;
    std::string_view want;
};

constexpr Case kCases[] = {
#include "merc_sheet_colours_cases.inc"
};

constexpr std::array<int, 3> kPenalties{ 0, -40, -100 };
constexpr std::array<std::size_t, 24> kStatIds{
    0, 2, 18, 21, 25, 31, 39, 40, 41, 42, 43, 44, 45, 46, 48, 49, 50, 51, 52, 53, 54, 55, 57, 58,
};
constexpr std::array<std::uint8_t, 5> kBlueBits{
    kPanelDefense, kPanelFire, kPanelLightning, kPanelCold, kPanelPoison,
};
constexpr std::array<std::uint8_t, 4> kRedBits{
    kPanelFire, kPanelLightning, kPanelCold, kPanelPoison,
};

std::string answer(std::string_view line) {
    std::istringstream row{ std::string(line) };
    int diff = 0;
    int base_life = 0;
    int max_life = 0;
    int armor_def = 0;
    int weapon_min = 0;
    int blue_mask = 0;
    int red_mask = 0;
    if (!d2d::test::read_in(row, diff, 0, 2)
        || !d2d::test::read_in(row, base_life, -100000, 100000)
        || !d2d::test::read_in(row, max_life, -100000, 100000)
        || !d2d::test::read_in(row, armor_def, -100000, 100000)
        || !d2d::test::read_in(row, weapon_min, -100000, 100000)
        || !d2d::test::read_in(row, blue_mask, 0, 31)
        || !d2d::test::read_in(row, red_mask, 0, 15)) {
        throw std::invalid_argument("invalid merc_sheet_colours case header");
    }
    StatSum gear{};
    for (const std::size_t stat_id : kStatIds) {
        int value = 0;
        if (!d2d::test::read_in(row, value, -100000, 100000)) {
            throw std::invalid_argument("invalid stat value in merc_sheet_colours case");
        }
        gear[stat_id] = value;
    }
    if (!(row >> std::ws).eof()) throw std::invalid_argument("trailing fields in merc_sheet_colours case");

    std::uint8_t blue = 0;
    for (std::size_t idx = 0; idx < kBlueBits.size(); ++idx) {
        if ((blue_mask & (1 << int(idx))) != 0) blue |= kBlueBits[idx];
    }
    std::uint8_t red = 0;
    for (std::size_t idx = 0; idx < kRedBits.size(); ++idx) {
        if ((red_mask & (1 << int(idx))) != 0) red |= kRedBits[idx];
    }
    const int penalty = kPenalties[std::size_t(diff)];
    const MercSheetUnit unit{
        .gear = &gear,
        .armor_defense = armor_def,
        .weapon_min = weapon_min,
        .blue = blue,
        .red = red,
        .res = {
            int(gear[39]) + penalty,
            int(gear[41]) + penalty,
            int(gear[43]) + penalty,
            int(gear[45]) + penalty,
        },
        .max_life = max_life,
        .base_life = base_life,
    };
    const auto colours = merc_sheet_colours(unit);
    std::string out;
    for (std::size_t idx = 0; idx < colours.size(); ++idx) {
        if (idx > 0) out.push_back(' ');
        out += std::to_string(colours[idx]);
    }
    return out;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc == 2) {
        std::ifstream input(argv[1]);
        if (!input) throw std::runtime_error(std::string("cannot open ") + argv[1]);
        std::string line;
        while (std::getline(input, line)) {
            if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
            std::puts(answer(line).c_str());
        }
        if (input.bad()) throw std::runtime_error(std::string("failed reading ") + argv[1]);
        return 0;
    }
    if (argc != 1) throw std::invalid_argument("usage: test_merc_sheet_colours [CASES]");
    int differ = 0;
    for (const auto& entry : kCases) {
        const auto got = answer(entry.input);
        if (got != entry.want) {
            std::fprintf(stderr, "FAIL: %.*s\n  got : %s\n  want: %.*s\n",
                         int(entry.input.size()), entry.input.data(), got.c_str(),
                         int(entry.want.size()), entry.want.data());
            ++differ;
        }
    }
    std::printf("%zu cases, %d differ\n", std::size(kCases), differ);
    return differ == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_merc_sheet_colours: %s\n", error.what());
    return 1;
}
