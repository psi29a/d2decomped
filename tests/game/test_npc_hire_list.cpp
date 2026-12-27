// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The hire list's offers and its reroll (World::hire_offers, World::hire_list) against game.exe's
// FUN_00576770 / FUN_00577010 answers: the entries listed, in order, and a list with none for hire rolled
// anew. Not compared: the roll itself (tools/emu/hire.py) and the classes that hire. Needs no game data.
// --cases FILE: the answers to the case lines of tools/emu/npc_hire_list.py.
#include <d2s_items.hpp>
#include <hire.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include "case_input.hpp"

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>

using namespace d2d::game;

namespace {

// d2d's answer to a case line `seq class rolled n offered:hired...`.
std::string answer(World& world, const std::string& line) {
    std::istringstream fields(line);
    int seq = 0, cls = 0, rolled = 0, count = 0;
    if (!(fields >> seq >> cls >> rolled) || !d2d::test::read_in(fields, count, 1, 32))
        throw std::invalid_argument("a malformed case line: " + line);
    auto& entries = world.hire_lists[0];
    entries.clear();
    for (std::string text; int(entries.size()) < count && fields >> text;) {
        if (text.size() != 3) throw std::invalid_argument("a malformed entry: " + line);
        const auto name = int(entries.size());
        entries.push_back({ name, 0x1000U + std::uint32_t(name), text[0] == '1', text[2] == '1' });
    }
    std::string sent;
    for (const auto& offer : world.hire_offers(0)) {
        assert(offer.seed == 0x1000U + std::uint32_t(offer.name));
        sent += (sent.empty() ? "" : ",") + std::to_string(offer.name);
    }
    const bool none = std::ranges::none_of(entries, d2d::rules::for_hire);
    const auto& after = world.hire_list(0);
    // a rerolled list holds the hireling row's 40 names, a case's 32 at most
    const bool rerolled = int(after.size()) != count;
    assert(rerolled == none);
    return std::to_string(seq) + " sent=" + (sent.empty() ? "-" : sent) + " rerolled=" + (rerolled ? "1" : "0");
}

struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "npc_hire_list_cases.inc"
};

}  // namespace

// game.exe's frozen answers; with --cases, the oracle's case lines.
int main(int argc, char** argv) try {
    d2d::test::TestData test;
    auto& row = test.data.rules.hirelings.emplace_back();
    row.version = 100; row.act = 1; row.difficulty = 1; row.level = 3; row.names = 40;
    World world(&test.data, -1, -1);
    world.actor->character.expansion = true;
    world.actor->character.stats.values[d2d::d2s::kLevel] = 10;
    if (argc > 2 && std::string_view(argv[1]) == "--cases") {
        std::ifstream input(argv[2]);
        if (!input) throw std::runtime_error(std::string("can't read ") + argv[2]);
        std::string line;
        while (std::getline(input, line))
            if (!line.empty()) std::printf("%s\n", answer(world, line).c_str());
        return 0;
    }
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases)
        if (const auto got = answer(world, oracle_case.line); got != oracle_case.expect && ++wrong <= 5)
            std::fprintf(stderr, "hire list: '%s': game.exe '%s', d2d '%s'\n", oracle_case.line, oracle_case.expect, got.c_str());
    assert(wrong == 0);
    std::puts("OK: the hire list's offers and reroll (FUN_00576770, FUN_00577010)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_npc_hire_list: %s\n", error.what());
    return 1;
}
