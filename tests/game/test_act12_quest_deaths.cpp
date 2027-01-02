// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Who acts 1's and 2's boss deaths credit: FUN_00590ec0, FUN_00595710, FUN_005965a0, FUN_00599020,
// FUN_0059c150 and FUN_0059d050 with their player and party callbacks.
// World::act1_kill / act2_kill against game.exe's answers (tools/emu/act12_quest_deaths.py, which
// lists the case line).
// Made-up rows (test_data.hpp): no game data.

#include <act1/andariel.hpp>
#include <act1/burial_grounds.hpp>
#include <act1/tower.hpp>
#include <act2/radament.hpp>
#include <act2/seven_tombs.hpp>
#include <act2/summoner.hpp>
#include <character.hpp>
#include <cues.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <quest.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include "../act4_quest_case.hpp"

#include <algorithm>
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

struct Spec { int where = 0, act = 1, party = -1, book = 0; std::string bits; };

// One player's `near:act:party:bits:book`.
Spec spec_of(const std::string& text) {
    std::istringstream fields(text);
    Spec spec;
    char colon = 0;
    using d2d::test::read_in;
    if (!read_in(fields, spec.where, 0, 3) || !(fields >> colon) || !read_in(fields, spec.act, 1, 2) || !(fields >> colon)
        || !read_in(fields, spec.party, -1, 1) || !(fields >> colon) || !std::getline(fields, spec.bits, ':')
        || !read_in(fields, spec.book, 0, 1))
        throw std::invalid_argument("a malformed player: " + text);
    return spec;
}

// One boss: its quest word, level, class and SuperUniques row, and its class voice line with the unit event.
struct Boss { const char* name; int word, level, type, super; const char* voice; int event; };
constexpr Boss kBosses[] = {
    { "a1q2", 2, d2d::rules::level_ids::kBurialGrounds, d2d::rules::monster_ids::kBloodRaven, -1, "amazon_act1_complete_burial", 0x22 },
    { "a1q5", 5, d2d::rules::level_ids::kTowerCellarLevel5, 45, d2d::rules::TowerQuest::kCountess, nullptr, 0x25 },
    { "a1q6", 6, d2d::rules::level_ids::kCatacombsLevel4, d2d::rules::monster_ids::kAndariel, -1, "amazon_act1_complete_andariel", 0x21 },
    { "a2q1", 9, d2d::rules::level_ids::kSewersLevel3, d2d::rules::monster_ids::kRadament, -1, "amazon_act2_complete_radament", 0x32 },
    { "a2q5", 13, d2d::rules::level_ids::kArcaneSanctuary, d2d::rules::monster_ids::kSummoner, -1, nullptr, 0 },
    { "a2q6", 14, d2d::rules::level_ids::kDurielsLair, d2d::rules::monster_ids::kDuriel, -1, nullptr, 0 },
};

// The quest word's set bits, `word.bit,...` or `-`.
std::string bits_text(const d2d::rules::QuestBits& bits, int word) {
    std::string out;
    for (int bit = 0; bit < 16; ++bit)
        if (d2d::rules::quest::bit(bits, word, bit)) out += (out.empty() ? "" : ",") + std::to_string(word) + "." + std::to_string(bit);
    return out.empty() ? "-" : out;
}

// d2d's answer to `seq QUEST OPEN KILLER P0 P1 P2`.
std::string answer(d2d::test::TestData& test, const std::string& line) {
    std::istringstream fields(line);
    int seq = 0, open = 0, killer = 0;
    std::string quest;
    std::array<std::string, 3> texts;
    using d2d::test::read_in;
    if (!(fields >> seq >> quest) || !read_in(fields, open, 0, 1) || !read_in(fields, killer, -1, 2)
        || !(fields >> texts[0] >> texts[1] >> texts[2]))
        throw std::invalid_argument("a malformed case line: " + line);
    const auto* const boss = std::ranges::find(kBosses, quest, [](const Boss& one) { return std::string(one.name); });
    if (boss == std::end(kBosses)) throw std::invalid_argument("an unknown quest: " + quest);
    std::array<Spec, 3> specs;
    for (std::size_t i = 0; i < 3; ++i) specs[i] = spec_of(texts[i]);

    // The boss's level: its room, the one next to it and a far one.
    Level lair, rogue, lut;
    lair.id = boss->level;
    rogue.id = d2d::rules::level_ids::kRogueEncampment;
    lut.id = d2d::rules::level_ids::kLutGholein;
    lair.ds1 = rogue.ds1 = lut.ds1 = d2d::ds1::Map(48, 8, 1, 1);
    for (const int left : { 0, 8, 40 }) lair.rooms.push_back({ .x = left, .y = 0, .width = 8, .height = 8 });
    Character character;
    character.character_class = 0;
    character.name = "Loner";
    World world(&test.data, -1, -1);
    world.level = &lair;
    world.fight.enter(&lair);
    world.loot.enter(&lair);   // drops land on this floor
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
        player.on_level = specs[i].where ? &lair : specs[i].act == 2 ? &lut : &rogue;
        constexpr std::array<float, 4> kAt{ 3, 3, 11, 43 };
        player.player.x = kAt[std::size_t(specs[i].where)];
        player.player.y = 3;
        player.character.header.quests[0] = act4_case::bits_of(specs[i].bits);
        if (specs[i].book) player.character.items.emplace_back().code = "ass";
    }
    std::vector<decltype(world.players)::value_type> away;
    for (std::size_t i = world.players.size(); i-- > 1;)
        if (!specs[i].where) {
            away.push_back(std::move(world.players[i]));
            world.players.erase(world.players.begin() + std::ptrdiff_t(i));
        }
    for (const auto& player : away) world.elsewhere.push_back(player.get());
    world.burial.open = world.tower.active = world.andy.active = world.radament.open = world.summoner.open = world.tombs.open = open != 0;
    const int killer_id = killer < 0 ? 0 : ids[std::size_t(killer)];
    world.act_as(killer > 0 && specs[std::size_t(killer)].where ? static_cast<World::Player&>(*heroes[std::size_t(killer)]) : world.lead());
    world.cues.due.clear();
    const Fight::Kill kill{ boss->type, 3, 3, lair.id, boss->super, 900, killer_id };
    world.act1_kill(kill, 4000);
    world.act2_kill(kill, 4000);
    world.elsewhere.clear();

    const int states[] = { world.burial.state, world.tower.state, world.andy.state, world.radament.state, world.summoner.state, world.tombs.state };
    std::string out = std::to_string(seq) + " " + std::to_string(states[boss - std::begin(kBosses)]);
    std::string next, events;
    for (std::size_t i = 0; i < 3; ++i) {
        out += " " + bits_text(heroes[i]->character.header.quests[0], boss->word);
        if (heroes[i]->character.header.progression != 0) next += (next.empty() ? "" : ",") + std::to_string(i);
        bool spoke = boss->super >= 0 && static_cast<World::Player&>(*heroes[i]).tower_line_held.has_value();
        if (boss->voice)
            spoke = std::ranges::any_of(world.cues.due, [&](const auto& cue) {
                return cue.unit == unit_key(kSoundOnPlayer, ids[i]) && cue.sound == test.data.sound_index.at(boss->voice);
            });
        if (spoke) events += (events.empty() ? "" : ",") + std::to_string(i) + "." + std::to_string(boss->event);
    }
    return out + " " + (next.empty() ? "-" : next) + " " + (events.empty() ? "-" : events) + " " + std::to_string(world.loot.ground.size());
}

// game.exe's answers to the oracle's cases.
constexpr act4_case::OracleCase kOracleCases[] = {
#include "../act12_quest_deaths_cases.inc"
};

}  // namespace

// The frozen answers; with --cases, the oracle's case file.
int main(int argc, char** argv) try {
    d2d::test::TestData test;
    for (const auto& boss : kBosses)
        if (boss.voice) test.data.sound_index.emplace(boss.voice, boss.event);
    // Andariel's gems and Radament's book show on the ground only with a flippy file.
    for (const auto* codes : { d2d::rules::AndyQuest::kChipped, d2d::rules::AndyQuest::kStandard })
        for (std::size_t i = 0; i < 7; ++i) test.data.rules.item_info[codes[i]].flippy = "gem";
    test.data.rules.item_info["ass"].flippy = "book";
    return act4_case::run(argc, argv, kOracleCases, [&](const std::string& line) { return answer(test, line); });
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_act12_quest_deaths: %s\n", error.what());
    return 1;
}
