// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Kashya's free mercenary (World::kashya_merc) against game.exe's FUN_00579180 answers: which listed
// entry is taken, or none with a merc already (the expansion: a dead one too). Not compared: Asheara's
// (World::act3_said, the same FUN_00579180) and the list's reroll. Needs no game data.
// --cases FILE: the answers to the case lines of tools/emu/npc_free_merc.py.
#include <d2s_items.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include "case_input.hpp"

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

using namespace d2d::game;

namespace {

// d2d's answer to a case line `seq exp merc rec offers spawn offered:hired...`, less game.exe's checked field.
std::string answer(World& world, const std::string& line) {
    std::istringstream fields(line);
    int seq = 0, expansion = 0, merc = 0, record = 0, offers = 0, spawn = 0;
    if (!(fields >> seq) || !d2d::test::read_in(fields, expansion, 0, 1) || !d2d::test::read_in(fields, merc, 0, 2)
        || !(fields >> record >> offers >> spawn))
        throw std::invalid_argument("a malformed case line: " + line);
    auto& entries = world.hire_lists[0];
    entries.clear();
    for (std::string text; entries.size() < 64 && fields >> text;) {
        if (text.size() != 3) throw std::invalid_argument("a malformed entry: " + line);
        const auto name = int(entries.size());
        entries.push_back({ name, 0x1000U + std::uint32_t(name), text[0] == '1', text[2] == '1' });
    }
    const auto before = entries;
    auto& character = world.actor->character;
    character.expansion = expansion != 0;
    character.header.merc_seed = merc != 0 ? 1U : 0U;
    character.header.merc_dead = merc == 2;
    world.kashya_merc();
    int taken = -1;
    for (std::size_t at = 0; at < before.size() && at < entries.size(); ++at)
        if (entries[at].hired != before[at].hired) taken = int(at);
    assert(taken < 0 || character.header.merc_seed == before[std::size_t(taken)].seed);
    return std::to_string(seq) + " taken=" + std::to_string(taken);
}

struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "npc_free_merc_cases.inc"
};

}  // namespace

// game.exe's frozen answers; with --cases, the oracle's case lines.
int main(int argc, char** argv) try {
    d2d::test::TestData test;
    for (const int version : { 0, 100 }) {
        auto& row = test.data.rules.hirelings.emplace_back();
        row.version = version; row.act = 1; row.difficulty = 1; row.level = 3; row.names = 8;
    }
    World world(&test.data, -1, -1);
    auto& stats = world.actor->character.stats;
    stats.values[d2d::d2s::kLevel] = 10;
    if (argc > 2 && std::string_view(argv[1]) == "--cases") {
        std::ifstream input(argv[2]);
        if (!input) throw std::runtime_error(std::string("can't read ") + argv[2]);
        std::string line;
        while (std::getline(input, line))
            if (!line.empty()) std::printf("%s\n", answer(world, line).c_str());
        return 0;
    }
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases) {
        const std::string expect = oracle_case.expect;
        if (const auto got = answer(world, oracle_case.line); got != expect.substr(0, expect.find(" checked=")) && ++wrong <= 5)
            std::fprintf(stderr, "free merc: '%s': game.exe '%s', d2d '%s'\n", oracle_case.line, oracle_case.expect, got.c_str());
    }
    assert(wrong == 0);
    std::puts("OK: Kashya's free mercenary (FUN_00579180)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_npc_free_merc: %s\n", error.what());
    return 1;
}
