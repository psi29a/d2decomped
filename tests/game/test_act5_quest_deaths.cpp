// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Who act 5's boss deaths credit: FUN_00587330, FUN_0058b7a0, FUN_0058c9a0 and FUN_0058df20 with their
// player and party callbacks. World::act5_kill against game.exe's answers (tools/emu/act5_quest_deaths.py,
// which lists the case line). An event is the jingle and the class line its unit event starts.
// Made-up rows (test_data.hpp): no game data.

#include <act5/betrayal.hpp>
#include <act5/eve.hpp>
#include <act5/rite.hpp>
#include <act5/siege.hpp>
#include <character.hpp>
#include <cues.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <quest.hpp>
#include <test_data.hpp>
#include <world.hpp>
#include <world/events.hpp>

#include "../act4_quest_case.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <variant>
#include <vector>

using namespace d2d::game;

namespace {

struct Spec { int where = 0, act = 1, party = -1, low = 0; std::string bits; };

// One player's `near:act:party:bits:low`.
Spec spec_of(const std::string& text) {
    std::istringstream fields(text);
    Spec spec;
    char colon = 0;
    using d2d::test::read_in;
    if (!read_in(fields, spec.where, 0, 3) || !(fields >> colon) || !read_in(fields, spec.act, 1, 5) || !(fields >> colon)
        || !read_in(fields, spec.party, -1, 1) || !(fields >> colon) || !std::getline(fields, spec.bits, ':')
        || !read_in(fields, spec.low, 0, 1))
        throw std::invalid_argument("a malformed player: " + text);
    return spec;
}

// One boss: its quest word, level, class and SuperUniques row.
struct Boss { const char* name; int word, level, type, super; const char* voice; const char* jingle; int event; };
constexpr Boss kBosses[] = {
    { "a5q1", 0x23, 110, 0x1f, d2d::rules::SiegeQuest::kShenk, "amazon_act5_defeat_overseer", "music_quest_shenk", 0x50 },
    { "a5q4", 0x26, 124, d2d::rules::BetrayalQuest::kNihlathak, -1, "amazon_act5_defeat_nihlathak", "music_quest_nihlathak", 0x52 },
    { "a5q5", 0x27, 120, 0x21c, -1, nullptr, nullptr, 0 },
    { "a5q6", 0x28, 132, d2d::rules::EveQuest::kBaal, -1, "amazon_act5_defeat_baal", "music_quest_baal", 0x53 },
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
    if (!(fields >> seq >> quest) || !read_in(fields, open, 0, 1) || !read_in(fields, killer, -1, 2) || !(fields >> texts[0] >> texts[1] >> texts[2]))
        throw std::invalid_argument("a malformed case line: " + line);
    const auto* const boss = std::ranges::find(kBosses, quest, [](const Boss& one) { return std::string(one.name); });
    if (boss == std::end(kBosses)) throw std::invalid_argument("an unknown quest: " + quest);
    std::array<Spec, 3> specs;
    for (std::size_t i = 0; i < 3; ++i) specs[i] = spec_of(texts[i]);

    // The boss's level: its room, the one next to it and a far one.
    Level lair, rogue, harrogath;
    lair.id = boss->level;
    rogue.id = d2d::rules::level_ids::kRogueEncampment;
    harrogath.id = d2d::rules::level_ids::kHarrogath;
    lair.ds1 = rogue.ds1 = harrogath.ds1 = d2d::ds1::Map(48, 8, 1, 1);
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
        player.on_level = specs[i].where ? &lair : specs[i].act == 5 ? &harrogath : &rogue;
        constexpr std::array<float, 4> kAt{ 3, 3, 11, 43 };
        player.player.x = kAt[std::size_t(specs[i].where)];
        player.player.y = 3;
        player.character.stats.values[d2d::d2s::kLevel] = specs[i].low ? 19 : 20;
        player.character.header.quests[0] = act4_case::bits_of(specs[i].bits);
    }
    std::vector<decltype(world.players)::value_type> away;
    for (std::size_t i = world.players.size(); i-- > 1;)
        if (!specs[i].where) {
            away.push_back(std::move(world.players[i]));
            world.players.erase(world.players.begin() + std::ptrdiff_t(i));
        }
    for (const auto& player : away) world.elsewhere.push_back(player.get());
    world.siege.open = world.betrayal.open = world.rite.open = world.eve.open = open != 0;
    world.rite.heard = world.rite.awake = true;
    world.rite.alive = 1;
    const int killer_id = killer < 0 ? 0 : ids[std::size_t(killer)];
    world.act_as(killer >= 0 && specs[std::size_t(killer)].where ? static_cast<World::Player&>(*heroes[std::size_t(killer)]) : world.lead());
    world.cues.due.clear();
    const Fight::Kill kill{ boss->type, 3, 3, lair.id, boss->super, 900, killer_id };
    world.act5_kill(kill, 4000);
    world.elsewhere.clear();

    std::string out = std::to_string(seq);
    std::string next, paid, events;
    for (std::size_t i = 0; i < 3; ++i) {
        const auto& bits = heroes[i]->character.header.quests[0];
        std::string text = bits_text(bits, boss->word);
        if (boss->word == 0x26)   // Nihlathak's credit reads the Prison of Ice
            for (const int bit : { 1, 0 })
                if (d2d::rules::quest::bit(bits, 0x25, bit)) text = "37." + std::to_string(bit) + (text == "-" ? "" : "," + text);
        out += " " + text;
        if (heroes[i]->character.header.progression != 0) next += (next.empty() ? "" : ",") + std::to_string(i);
        if (boss->voice) {
            const bool spoke = std::ranges::any_of(world.cues.due, [&](const auto& cue) {
                return cue.unit == unit_key(kSoundOnPlayer, ids[i]) && cue.sound == test.data.sound_index.at(boss->voice);
            });
            const bool jingle = std::ranges::any_of(static_cast<World::Player&>(*heroes[i]).events, [&](const auto& event) {
                const auto* music = std::get_if<ev::MusicCue>(&event);
                return music && music->sound == test.data.sound_index.at(boss->jingle);
            });
            if (spoke != jingle) events += "half ";
            if (spoke) events += (events.empty() ? "" : ",") + std::to_string(i) + "." + std::to_string(boss->event);
        }
        if (heroes[i]->character.stats.get(d2d::d2s::kExp) != 0) paid += (paid.empty() ? "" : ",") + std::to_string(i);
    }
    return out + " " + (next.empty() ? "-" : next) + " " + (events.empty() ? "-" : events) + " " + (paid.empty() ? "-" : paid) + " " + std::to_string(world.loot.ground.size());
}

// game.exe's answers to the oracle's cases.
constexpr act4_case::OracleCase kOracleCases[] = {
#include "../act5_quest_deaths_cases.inc"
};

}  // namespace

// The frozen answers; with --cases, the oracle's case file.
int main(int argc, char** argv) try {
    d2d::test::TestData test;
    auto& types = test.data.monsters.types;
    types.resize(std::max<std::size_t>(types.size(), 0x230));
    test.data.mon_bin.resize(0x2c6);
    for (const std::size_t uber : { std::size_t{ 0x2c0 }, std::size_t{ 0x2c1 }, std::size_t{ 0x2c5 } }) test.data.mon_bin[uber] = uber;   // act5_kill looks them up: no case's boss
    for (const std::size_t row : { std::size_t{ 0x1f }, std::size_t{ d2d::rules::BetrayalQuest::kNihlathak }, std::size_t{ 0x21c }, std::size_t{ d2d::rules::EveQuest::kBaal } }) {
        types[row].base = int(row);
        test.data.mon_bin[row] = row;
    }
    for (const auto& boss : kBosses)
        if (boss.voice) { test.data.sound_index.emplace(boss.voice, boss.event); test.data.sound_index.emplace(boss.jingle, boss.event + 0x100); }
    test.data.rules.item_info["gld"].flippy = "gold";
    test.data.max_level = 99;
    for (int level = 0; level <= 99; ++level) test.data.exp_next.push_back(std::int64_t(level) * 1000000);
    return act4_case::run(argc, argv, kOracleCases, [&](const std::string& line) { return answer(test, line); });
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_act5_quest_deaths: %s\n", error.what());
    return 1;
}
