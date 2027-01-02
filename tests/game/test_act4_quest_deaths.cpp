// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Who Izual's and Diablo's deaths credit: FUN_005b4020 and FUN_005b52e0 with their player callbacks
// (FUN_005b3f20, LAB_005b3de0, LAB_005b3d70, LAB_005b3cd0, FUN_005b5140, FUN_005b4d20, LAB_005b4df0,
// FUN_005b4da0, LAB_005b4970). World::act4_kill against game.exe's answers (tools/emu/act4_quest_deaths.py,
// which lists the case line). Made-up rows (test_data.hpp): no game data.

#include <act4/izual.hpp>
#include <act4/terror.hpp>
#include <character.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <quest.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include "../act4_quest_case.hpp"

#include <array>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct Spec { int where = 0, act = 1, party = -1; std::string bits; };

// One player's `near:act:party:bits`.
Spec spec_of(const std::string& text) {
    std::istringstream fields(text);
    Spec spec;
    char colon = 0;
    using d2d::test::read_in;
    if (!read_in(fields, spec.where, 0, 2) || !(fields >> colon) || !read_in(fields, spec.act, 1, 4) || !(fields >> colon)
        || !read_in(fields, spec.party, -1, 1) || !(fields >> colon) || !(fields >> spec.bits))
        throw std::invalid_argument("a malformed player: " + text);
    return spec;
}

// The act 4 words' set bits, `word.bit,...` or `-`.
std::string bits_text(const d2d::rules::QuestBits& bits) {
    std::string out;
    for (int word = 0x18; word <= 0x1c; ++word)
        for (int bit = 0; bit < 16; ++bit)
            if (d2d::rules::quest::bit(bits, word, bit)) out += (out.empty() ? "" : ",") + std::to_string(word) + "." + std::to_string(bit);
    return out.empty() ? "-" : out;
}

// d2d's answer to `seq QUEST OPEN EXPANSION KILLER STATE P0 P1 P2`.
std::string answer(const d2d::test::TestData& test, const std::string& line) {
    std::istringstream fields(line);
    int seq = 0, open = 0, expansion = 0, killer = 0, state = 0;
    std::string quest;
    std::array<std::string, 3> texts;
    using d2d::test::read_in;
    if (!(fields >> seq >> quest) || !read_in(fields, open, 0, 1) || !read_in(fields, expansion, 0, 1) || !read_in(fields, killer, -1, 2)
        || !read_in(fields, state, 0, 5) || !(fields >> texts[0] >> texts[1] >> texts[2]))
        throw std::invalid_argument("a malformed case line: " + line);
    std::array<Spec, 3> specs;
    for (std::size_t i = 0; i < 3; ++i) specs[i] = spec_of(texts[i]);
    const bool izual = quest == "a4q1";

    Level lair, town, camp;
    lair.id = d2d::rules::level_ids::kRiverOfFlame;
    town.id = d2d::rules::level_ids::kPandemoniumFortress;
    camp.id = d2d::rules::level_ids::kRogueEncampment;
    lair.ds1 = town.ds1 = camp.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    lair.rooms.push_back({ .x = 0, .y = 0, .width = 8, .height = 8 });
    Character character;
    character.character_class = 0;
    character.name = "Loner";
    character.expansion = expansion != 0;
    character.header.status = expansion ? 0x20 : 0;
    World world(&test.data, -1, -1);
    world.level = &lair;
    world.fight.enter(&lair);
    world.actor->character = character;
    for (int i = 1; i < 3; ++i) world.join(character, true);
    world.split_levels = true;
    std::array<int, 3> ids{};
    std::array<Fight::Hero*, 3> heroes{};
    for (std::size_t i = 0; i < 3; ++i) {
        auto& player = *world.players[i];
        ids[i] = player.id;
        heroes[i] = &player;
        player.party = specs[i].party < 0 ? -1 : specs[i].party + 1;
        player.on_level = specs[i].where ? &lair : specs[i].act == 4 ? &town : &camp;
        player.player.x = player.player.y = 3;
        player.character.header.quests[0] = act4_case::bits_of(specs[i].bits);
    }
    std::vector<decltype(world.players)::value_type> away;
    for (std::size_t i = world.players.size(); i-- > 1;)
        if (!specs[i].where) {
            away.push_back(std::move(world.players[i]));
            world.players.erase(world.players.begin() + std::ptrdiff_t(i));
        }
    for (const auto& player : away) world.elsewhere.push_back(player.get());
    world.act_as(world.lead());
    world.izual.open = world.terror.open = open != 0;
    world.izual.state = world.terror.state = state;
    const Fight::Kill kill{ izual ? d2d::rules::IzualQuest::kIzual : d2d::rules::TerrorQuest::kDiablo, 3, 3, lair.id, -1, 900,
                            killer < 0 ? 0 : ids[std::size_t(killer)] };
    world.act4_kill(kill, 4000);
    world.elsewhere.clear();

    std::string out = std::to_string(seq) + " " + std::to_string(izual ? world.izual.state : world.terror.state) + " "
        + std::to_string(int(izual ? world.izual.ghost_due : world.terror.dead));
    std::string next;
    for (std::size_t i = 0; i < 3; ++i) {
        out += " " + bits_text(heroes[i]->character.header.quests[0]);
        if (heroes[i]->character.header.progression >= 4) next += (next.empty() ? "" : ",") + std::to_string(i);
    }
    return out + " " + (next.empty() ? "-" : next);
}

// game.exe's answers to the oracle's cases.
constexpr act4_case::OracleCase kOracleCases[] = {
#include "../act4_quest_deaths_cases.inc"
};

}  // namespace

// The frozen answers; with --cases, the oracle's case file.
int main(int argc, char** argv) try {
    const d2d::test::TestData test;
    return act4_case::run(argc, argv, kOracleCases, [&](const std::string& line) { return answer(test, line); });
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_act4_quest_deaths: %s\n", error.what());
    return 1;
}
