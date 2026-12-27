// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Who the Council's and Mephisto's deaths credit: FUN_005bbc00 and FUN_005bc8b0 with their player and
// party callbacks. World::act3_kill against game.exe's answers (tools/emu/act3_quest_deaths.py, which
// lists the case line). --cases also takes Mephisto's (docs/research/re/quests-verified.md: d2d differs).
// Made-up rows (test_data.hpp): no game data.

#include <character.hpp>
#include <cues.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <quests.hpp>
#include <quests_act3.hpp>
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

struct Spec { int where = 0, act = 1, party = -1; std::string bits; };

// One player's `near:act:party:bits:book`, the book unused.
Spec spec_of(const std::string& text) {
    std::istringstream fields(text);
    Spec spec;
    int book = 0;
    char colon = 0;
    using d2d::test::read_in;
    if (!read_in(fields, spec.where, 0, 3) || !(fields >> colon) || !read_in(fields, spec.act, 1, 3) || !(fields >> colon)
        || !read_in(fields, spec.party, -1, 1) || !(fields >> colon) || !std::getline(fields, spec.bits, ':')
        || !read_in(fields, book, 0, 1))
        throw std::invalid_argument("a malformed player: " + text);
    return spec;
}

// One boss: its quest word, level, class and SuperUniques row, and its class voice line with the unit event.
struct Boss { const char* name; int word, level, type, super; const char* voice; int event; };
constexpr Boss kBosses[] = {
    { "a3q5", 0x15, d2d::rules::level_ids::kTravincal, 345, 26, "amazon_act3_complete_blackened", 0x40 },
    { "a3q6", 0x16, d2d::rules::level_ids::kDuranceOfHateLevel3, d2d::rules::monster_ids::kMephisto, -1, "amazon_act3_complete_guardian", 0x42 },
};

// The quest word's set bits, `word.bit,...` or `-`.
std::string bits_text(const d2d::rules::QuestBits& bits, int word) {
    std::string out;
    for (int bit = 0; bit < 16; ++bit)
        if (d2d::rules::quest::bit(bits, word, bit)) out += (out.empty() ? "" : ",") + std::to_string(word) + "." + std::to_string(bit);
    return out.empty() ? "-" : out;
}

// d2d's answer to `seq QUEST OPEN KILLER LEFT ORB P0 P1 P2`.
std::string answer(d2d::test::TestData& test, const std::string& line) {
    std::istringstream fields(line);
    int seq = 0, open = 0, killer = 0, left = 0, orb = 0;
    std::string quest;
    std::array<std::string, 3> texts;
    using d2d::test::read_in;
    if (!(fields >> seq >> quest) || !read_in(fields, open, 0, 1) || !read_in(fields, killer, -1, 2) || !read_in(fields, left, 1, 2)
        || !read_in(fields, orb, 0, 1) || !(fields >> texts[0] >> texts[1] >> texts[2]))
        throw std::invalid_argument("a malformed case line: " + line);
    const auto* const boss = std::ranges::find(kBosses, quest, [](const Boss& one) { return std::string(one.name); });
    if (boss == std::end(kBosses)) throw std::invalid_argument("an unknown quest: " + quest);
    std::array<Spec, 3> specs;
    for (std::size_t i = 0; i < 3; ++i) specs[i] = spec_of(texts[i]);

    // The boss's level: its room, the one next to it and a far one.
    Level lair, rogue, docks;
    lair.id = boss->level;
    rogue.id = d2d::rules::level_ids::kRogueEncampment;
    docks.id = d2d::rules::level_ids::kKurastDocks;
    lair.ds1 = rogue.ds1 = docks.ds1 = d2d::ds1::Map(48, 8, 1, 1);
    for (const int room_x : { 0, 8, 40 }) lair.rooms.push_back({ .x = room_x, .y = 0, .width = 8, .height = 8 });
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
        player.on_level = specs[i].where ? &lair : specs[i].act == 3 ? &docks : &rogue;
        constexpr std::array<float, 4> kAt{ 3, 3, 11, 43 };
        player.player.x = kAt[std::size_t(specs[i].where)];
        player.player.y = 3;
        player.character.header.quests[0] = act4_case::bits_of(specs[i].bits);
    }
    std::vector<decltype(world.players)::value_type> away;
    for (std::size_t i = world.players.size(); i-- > 1;)
        if (!specs[i].where) {
            away.push_back(std::move(world.players[i]));
            world.players.erase(world.players.begin() + std::ptrdiff_t(i));
        }
    for (const auto& player : away) world.elsewhere.push_back(player.get());
    world.temple.open = world.guardian.open = open != 0;
    world.temple.flail_dropped = world.temple.cube_dropped = true;   // both drop rounds done
    world.temple.council = left;
    world.temple.orb_broken = orb != 0;
    const int killer_id = killer < 0 ? 0 : ids[std::size_t(killer)];
    world.act_as(killer > 0 && specs[std::size_t(killer)].where ? static_cast<World::Player&>(*heroes[std::size_t(killer)]) : world.lead());
    world.cues.due.clear();
    const Fight::Kill kill{ boss->type, 3, 3, lair.id, boss->super, 900, killer_id };
    world.act3_kill(kill, 4000);
    world.elsewhere.clear();

    const bool council = boss->super >= 0;
    std::string out = std::to_string(seq) + " " + std::to_string(council ? world.temple.state : world.guardian.state);
    std::string next, events;
    for (std::size_t i = 0; i < 3; ++i) {
        const auto& bits = heroes[i]->character.header.quests[0];
        std::string text = bits_text(bits, boss->word);
        // The Council's share reads Khalim's Will done (word 0x12 bit 0).
        if (council && d2d::rules::quest::bit(bits, 0x12, 0)) text = text == "-" ? "18.0" : "18.0," + text;
        out += " " + text;
        if (heroes[i]->character.header.progression != 0) next += (next.empty() ? "" : ",") + std::to_string(i);
        const bool spoke = std::ranges::any_of(world.cues.due, [&](const auto& cue) {
            return cue.unit == unit_key(kSoundOnPlayer, ids[i]) && cue.sound == test.data.sound_index.at(boss->voice);
        });
        if (spoke) events += (events.empty() ? "" : ",") + std::to_string(i) + "." + std::to_string(boss->event);
    }
    return out + " " + (next.empty() ? "-" : next) + " " + (events.empty() ? "-" : events) + " " + std::to_string(world.loot.ground.size());
}

// game.exe's answers to the oracle's cases.
constexpr act4_case::OracleCase kOracleCases[] = {
#include "../act3_quest_deaths_cases.inc"
};

}  // namespace

// The frozen answers; with --cases, the oracle's case file.
int main(int argc, char** argv) try {
    d2d::test::TestData test;
    for (const auto& boss : kBosses) test.data.sound_index.emplace(boss.voice, boss.event);
    test.data.rules.item_info["mss"].flippy = "stone";   // Mephisto's Soulstone shows on the ground only with a flippy file
    return act4_case::run(argc, argv, kOracleCases, [&](const std::string& line) { return answer(test, line); });
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_act3_quest_deaths: %s\n", error.what());
    return 1;
}
