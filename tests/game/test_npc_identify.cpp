// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Cain's identify (cmd::Identify) against game.exe's FUN_00578460 answers: the items identified and the
// gold and stash left, short gold and quest 4's bits included. Not compared: the S->C 0x2a code (d2d sends
// none for a short player, game.exe 0xc). The World needs the game files.
// --cases FILE: the answers to the case lines of tools/emu/npc_identify.py.
#include <d2s_items.hpp>
#include <protocol.hpp>
#include <quests.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include "case_input.hpp"

#include <cassert>
#include <cstdio>
#include <exception>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

using namespace d2d::game;

namespace {

// d2d's answer to a case line `seq talk class q0 q1 gold stash n where:identified...`, less game.exe's code.
std::string answer(World& world, const std::string& line) {
    std::istringstream fields(line);
    int seq = 0, talk = 0, cls = 0, quest_done = 0, reward_due = 0, gold = 0, stash = 0, count = 0;
    if (!(fields >> seq >> talk >> cls >> quest_done >> reward_due >> gold >> stash) || !d2d::test::read_in(fields, count, 0, 16))
        throw std::invalid_argument("a malformed case line: " + line);
    auto& hero = *world.actor;
    auto& items = hero.character.items;
    items.clear();
    for (int at = 0; at < count; ++at) {
        std::string text;
        if (!(fields >> text) || text.size() < 3) throw std::invalid_argument("a malformed item: " + line);
        const auto where = text.substr(0, text.size() - 2);
        auto& item = items.emplace_back();
        item.id = 100 + at;
        item.code = "rin";
        item.identified = text.back() == '1';
        item.location = where == "worn" ? d2d::d2s::item_location::kEquipped : where == "belt" ? d2d::d2s::item_location::kBelt : d2d::d2s::item_location::kStored;
        item.panel = where == "cube" ? d2d::d2s::item_panel::kCube : where == "stash" ? d2d::d2s::item_panel::kStash : d2d::d2s::item_panel::kInventory;
    }
    d2d::rules::quest::set(world.quests(), 4, 0, quest_done != 0);
    d2d::rules::quest::set(world.quests(), 4, 1, reward_due != 0);
    hero.character.stats.values[d2d::d2s::kGold] = gold;
    hero.character.stats.values[d2d::d2s::kGoldBank] = stash;
    world.apply(cmd::Identify{}, 1000);
    std::string ids;
    for (const auto& item : items) ids += item.identified ? '1' : '0';
    return std::to_string(seq) + " gold=" + std::to_string(hero.character.stats.values[d2d::d2s::kGold])
           + " stash=" + std::to_string(hero.character.stats.values[d2d::d2s::kGoldBank]) + " ids=" + (ids.empty() ? "-" : ids);
}

// game.exe's line without its code field.
std::string without_code(std::string line) {
    const auto start = line.find(" code=");
    const auto end = line.find(' ', start + 1);
    if (start != std::string::npos) line.erase(start, end - start);
    return line;
}

struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "npc_identify_cases.inc"
};

}  // namespace

// game.exe's frozen answers; with --cases, the oracle's case lines.
int main(int argc, char** argv) try {
    d2d::test::TestData test;
    World world(&test.data, -1, -1);
    auto& hero = *world.actor;
    hero.character.stats.values[d2d::d2s::kLevel] = 30;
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
        if (const auto got = answer(world, oracle_case.line); got != without_code(oracle_case.expect) && ++wrong <= 5)
            std::fprintf(stderr, "identify: '%s': game.exe '%s', d2d '%s'\n", oracle_case.line, oracle_case.expect, got.c_str());
    assert(wrong == 0);
    std::puts("OK: Cain's identify (FUN_00578460)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_npc_identify: %s\n", error.what());
    return 1;
}
