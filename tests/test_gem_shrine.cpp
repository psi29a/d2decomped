// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The gem shrine's choice (FUN_00582c40, FUN_00582ac0): which gem goes and
// which is dropped, drop spots that fail and the chipped gem's rand(6)
// included, against game.exe's answers. Needs no game data.
// --cases FILE: the answers to tools/emu/gem_shrine_drop.py's case file.
#include <d2s_items.hpp>
#include <rules.hpp>
#include <shrines.hpp>

#include "case_input.hpp"

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace {

// d2d's answer to a case line `seq lo hi full n better...`: n inventory gems, each with its BetterGem code;
// bit k of `full` set: the k-th placing finds no spot.
std::string answer(const std::string& line) {
    std::istringstream fields(line);
    int seq = 0, count = 0;
    std::uint32_t low = 0, high = 0, full = 0;
    if (!(fields >> seq >> low >> high >> full) || !d2d::test::read_in(fields, count, 0, 32))
        throw std::invalid_argument("a malformed case line: " + line);
    d2d::rules::Tables tables;
    std::vector<d2d::d2s::Item> items(static_cast<std::size_t>(count));
    for (std::size_t index = 0; index < items.size(); ++index) {
        auto& item = items[index];
        item.code = "g" + std::to_string(index);
        item.location = d2d::d2s::item_location::kStored;
        item.panel = d2d::d2s::item_panel::kInventory;
        if (!(fields >> tables.item_base[item.code].better_gem)) throw std::invalid_argument("a malformed case line: " + line);
    }
    d2d::rules::Rng seed{ low };
    seed.high = high;
    std::string placed = "-";
    int attempt = 0;
    const auto gem = d2d::rules::gem_shrine(tables, items, seed, [&](const std::string& code) {
        if (((full >> std::min(attempt++, 31)) & 1U) != 0) return false;
        placed = code;
        return true;
    });
    return std::to_string(seq) + " drop=" + placed + " taken=" + std::to_string(gem.taken ? int(*gem.taken) : -1) + " seed="
           + std::to_string(seed.low) + "," + std::to_string(seed.high);
}

// Answers gem_shrine_drop.py's case file.
void run_cases(const char* path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error(std::string("can't read ") + path);
    std::string line;
    while (std::getline(input, line))
        if (line.find_first_not_of(" \t\r") != std::string::npos) std::printf("%s\n", answer(line).c_str());
}

// game.exe's answers to 200 cases.
struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "gem_shrine_cases.inc"
};

}  // namespace

// game.exe's frozen answers; with --cases, the oracle's case file.
int main(int argc, char** argv) try {
    if (argc > 2 && std::string_view(argv[1]) == "--cases") {
        run_cases(argv[2]);
        return 0;
    }
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases)
        if (const auto got = answer(oracle_case.line); got != oracle_case.expect && ++wrong <= 5)
            std::fprintf(stderr, "gem shrine: game.exe '%s', d2d '%s'\n", oracle_case.expect, got.c_str());
    assert(wrong == 0);
    std::puts("OK: the gem shrine's gem (FUN_00582c40)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_gem_shrine: %s\n", error.what());
    return 1;
}
