// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Prison of Ice against game.exe's own functions (Quests/a5q3.cpp,
// tools/emu/quest_anya_steps.py): the join, the chain, the talks, the balloons,
// the log, what's heard, the level changes, and in a World the frozen Anya's
// object, Nihlathak in the Halls of Vaught, Anya back in Harrogath and the item
// she gives. No game data.
//   test_quest_anya_steps CASES   d2d's answers, to diff with the oracle's
#include <ai/units.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_builder.hpp>
#include <level_ids.hpp>
#include <npc.hpp>
#include <quest_case.hpp>
#include <quest_party.hpp>
#include <quests.hpp>
#include <quests_act5.hpp>
#include <rules.hpp>
#include <txt.hpp>

#include <world.hpp>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

using namespace d2d::game;
using Prison = d2d::rules::PrisonQuest;
using d2d::test::Numbers;
namespace ids = d2d::rules::level_ids;

namespace {
constexpr d2d::test::OracleCase kCases[] = {
#include "../quest_anya_steps_cases.inc"
};

// An item code as game.exe's dword, 0 for none.
long long code_number(const char* code) {
    if (!code) return 0;
    std::string padded(code);
    padded.resize(4, ' ');
    std::uint32_t number = 0;
    for (std::size_t at = 4; at-- > 0;) number = number << 8 | std::uint8_t(padded[at]);
    return number;
}

d2d::txt::Table table(std::string_view text) { return d2d::txt::Table(std::as_bytes(std::span(text.data(), text.size()))); }

Npc& marker(Level& level, int object_id) {
    auto& npc = level.npcs.emplace_back();
    npc.root = "objects";
    npc.object_id = object_id;
    npc.x = 10; npc.y = 10;
    return npc;
}

// The level's one room, up.
void room_up(World& world, Level& level) {
    level.rooms.push_back({ .x = 0, .y = 0, .width = 20, .height = 20 });
    auto& in_play = world.fight.spawning.levels[&level];
    in_play.order.push_back(0);
    in_play.rooms_up = { true };
    in_play.room_seeds = { d2d::rules::Rng{ 1 } };
}

// Frozen Anya's object (fana) by the Frozen River's marker.
Numbers river(bool open, bool made) {
    d2d::test::QuestParty party(Prison::kQuest, { ids::kFrozenRiver, ids::kFrozenRiver, ids::kFrozenRiver });
    auto& world = party.world;
    auto& level = party.levels[0];
    auto builder = std::make_shared<GameData::LevelBuilder>();
    builder->objects = table("Id\tToken\tInitFn\tPreOperate\n558\tfw\t0\t0\n");
    builder->obj_row["558"] = 0;
    party.test.data.builder = std::move(builder);
    marker(level, Prison::kRiverMarker);
    room_up(world, level);
    world.prison.open = open;
    world.prison.fana_made = made;
    std::ptrdiff_t count = 0;
    for (std::uint32_t frame = 0; frame < 2 * Prison::kFanaFrames; ++frame) world.prison_update(1000 + frame * 40);
    for (const auto& npc : level.npcs)
        if (npc.object_id == Prison::kFana && std::abs(npc.x - 10) < 0.2f && std::abs(npc.y - 10) < 0.2f) ++count;
    return { count };
}

// Nihlathak by the Halls of Vaught's marker.
Numbers halls(bool left, bool made) {
    d2d::test::QuestParty party(Prison::kQuest, { ids::kHallsOfVaught, ids::kHallsOfVaught, ids::kHallsOfVaught });
    auto& world = party.world;
    auto& level = party.levels[0];
    party.test.monster(3, "nihlathakboss");
    party.test.mon_level(1, 100, 10, 10, 10);
    party.test.data.superuniques.resize(std::size_t(Prison::kNihlathakBoss) + 1);
    party.test.data.superuniques.back().type = 3;
    marker(level, Prison::kNihlathakMarker);
    room_up(world, level);
    world.prison.town_left = left;
    world.nihlathak_made = made;
    world.prison_update(1000);
    world.prison_update(1040);
    return { std::ranges::count_if(world.fight.monsters, [](const Monster& monster) {
        return monster.super == Prison::kNihlathakBoss && std::abs(monster.unit.x - 10) < 0.5f && std::abs(monster.unit.y - 10) < 0.5f; }) };
}

// Anya back in Harrogath, by her marker.
Numbers home(bool has_marker, bool made) {
    d2d::test::QuestParty party(Prison::kQuest, { ids::kFrozenRiver, ids::kFrozenRiver, ids::kFrozenRiver });
    auto& world = party.world;
    auto& data = party.test.data;
    auto town = std::make_unique<Level>();
    town->id = ids::kHarrogath;
    town->ds1 = d2d::ds1::Map(20, 20, 1, 1);
    town->walk.assign(std::size_t(100 * 100), 0);
    if (has_marker) marker(*town, Prison::kAnyaMarker);
    data.mon_npc.resize(1);
    data.mon_npc[0].code = "0a";
    data.mon_npc[0].hc_idx = Prison::kAnya;
    data.mon_bin.assign(std::size_t(Prison::kAnya) + 1, 0);
    if (made) town->npcs.push_back(data.mon_npc[0]);
    const auto& at_home = *town;
    data.levels[ids::kHarrogath] = std::move(town);
    world.prison.anya = 2;
    const auto before = at_home.npcs.size();
    world.act5_hide();
    world.act5_hide();
    return { static_cast<long long>(at_home.npcs.size() - before) };
}

// What the other two get when one hears Malah's 20116 or goes elsewhere.
Numbers others(const std::string& kind, std::span<const int> fields) {
    d2d::test::QuestParty party(Prison::kQuest, { ids::kHarrogath, ids::kHarrogath, ids::kHarrogath });
    auto& world = party.world;
    const std::size_t words = kind == "told" ? 0 : 4;
    for (std::size_t index = 0; index < 3; ++index) party.set(index, fields[words + index], -1);
    if (kind == "told") {
        world.prison.state = 1;
        world.act5_said(Prison::kMalah, Prison::kTold);
    } else {
        world.prison.state = fields[2];
        world.prison.log = fields[3];
        Level from{}, into{};
        from.id = fields[0];
        into.id = fields[1];
        world.act5_enter(from, into);
    }
    return { party.word(0), party.word(1), party.word(2) };
}

Numbers said(std::span<const int> fields) {
    Prison prison;
    d2d::rules::QuestBits bits{};
    d2d::test::set_quest_word(bits, Prison::kQuest, fields[2]);
    prison.state = fields[3]; prison.log = fields[4]; prison.open = fields[5] != 0;
    prison.anya = fields[6]; prison.potions = fields[7]; prison.scroll_again = fields[8] != 0;
    d2d::rules::Rng rng{ 1 };
    rng.high = 0;
    const auto heard = prison.said(bits, fields[0], fields[1], fields[9] != 0, fields[10] != 0, 0, 0, [&] { return rng.next(); });
    return { prison.state, prison.log, prison.told_heard, prison.potion_heard, prison.scroll_again, prison.potions, prison.anya, prison.town_left,
             code_number(heard.give), heard.give ? heard.rare ? 6 : 2 : 0, heard.anya_home, d2d::test::quest_word(bits, Prison::kQuest) };
}

// Anya's item from her thanks in a World: a single player's, or a hosted one's (game +0x6a not 3).
Numbers reward(std::span<const int> fields) {
    if (fields[0] < 0 || fields[0] > 2) throw std::invalid_argument("a difficulty outside 0..2");
    d2d::test::QuestParty party(Prison::kQuest, { ids::kHarrogath, ids::kHarrogath, ids::kHarrogath });
    auto& world = party.world;
    auto& player = *party.players[0];
    for (const auto& by_class : Prison::kAnyaItems)
        for (const auto& items : by_class)
            for (const char* code : items) party.test.data.rules.item_info[code].flippy = "flp";   // none: it does not lie on the floor
    party.levels[0].rooms.push_back({ .x = 0, .y = 0, .width = 20, .height = 20 });
    player.player.x = player.player.y = 10;
    player.character.header.difficulty = {};
    player.character.header.difficulty[std::size_t(fields[0])] = 0x80;
    player.character.header.cls = std::uint8_t(fields[1]);
    player.character.stats.values[d2d::d2s::kLevel] = fields[3];
    party.set(0, 1 << 1, -1);
    world.split_levels = fields[2] != 3;
    auto& seed = world.fight.spawning.quests;
    seed.low = std::uint32_t(fields[4]);
    seed.high = std::uint32_t(fields[5]);
    world.act5_said(Prison::kAnya, Prison::kAnyaReward);
    const auto& carried = player.character.items;
    if (carried.size() + world.loot.ground.size() != 1) return {};
    const auto& given = carried.empty() ? world.loot.ground.front().item : carried.front();
    return { code_number(given.code.c_str()), given.quality, seed.low, seed.high };
}

Numbers init() {
    Prison prison;
    Numbers out{ prison.state, prison.log };
    // The base is the state its log is over from.
    const d2d::rules::QuestBits none{};
    prison.log = 3;
    while (prison.log_state(none, false) == 3) ++prison.state;
    out.push_back(prison.state);
    // The record its chain passes on to.
    d2d::test::QuestParty party(Prison::kQuest, { ids::kHarrogath, ids::kHarrogath, ids::kHarrogath });
    auto& world = party.world;
    world.siege.open = world.rescue.open = world.prison.open = false;
    world.act5_chain();
    out.push_back(world.betrayal.state == 1 ? d2d::rules::BetrayalQuest::kQuest - 4 : 0);   // record 0x22 has word 0x26
    out.push_back(Prison::kQuest);
    out.push_back(Prison{}.anya);
    out.push_back(Prison{}.town_left);
    return out;
}

// The chain as World::act5_chain runs it, siege and rescue done.
Numbers chain(int state, bool open) {
    d2d::test::QuestParty party(Prison::kQuest, { ids::kHarrogath, ids::kHarrogath, ids::kHarrogath });
    auto& world = party.world;
    world.siege.open = world.rescue.open = false;
    world.prison.state = state;
    world.prison.open = open;
    world.act5_chain();
    return { world.prison.state, world.betrayal.state == 1 };
}

Numbers answer(const std::string& kind, std::span<const int> fields) {
    const auto want = [&](std::size_t count) { if (fields.size() != count) throw std::invalid_argument("a case of " + kind); };
    if (kind == "init") return init();
    if (kind == "block") { want(1); return d2d::test::block_row(Prison::kBlocks, fields[0]); }
    if (kind == "chain") { want(2); return chain(fields[0], fields[1] != 0); }
    if (kind == "said") { want(11); return said(fields); }
    if (kind == "reward") { want(6); return reward(fields); }
    if (kind == "told") { want(3); return others(kind, fields); }
    if (kind == "crowd") { want(7); return others(kind, fields); }
    if (kind == "river") { want(2); return river(fields[0] != 0, fields[1] != 0); }
    if (kind == "halls") { want(2); return halls(fields[0] != 0, fields[1] != 0); }
    if (kind == "home") { want(2); return home(fields[0] != 0, fields[1] != 0); }
    Prison prison;
    d2d::rules::QuestBits bits{};
    if (kind == "join") {
        want(2);
        d2d::test::set_quest_word(bits, Prison::kQuest, fields[0]);
        prison.join(bits, fields[1] != 0);
        return { prison.state, prison.log, prison.potions, prison.anya, prison.town_left };
    }
    if (kind == "log") {
        want(6);
        d2d::test::set_quest_word(bits, Prison::kQuest, fields[0]);
        prison.state = fields[1]; prison.log = fields[2]; prison.open = fields[3] != 0;
        return { prison.log_state(bits, fields[4] != 0) };
    }
    if (kind == "level") {
        want(8);
        d2d::test::set_quest_word(bits, Prison::kQuest, fields[2]);
        prison.state = fields[3]; prison.log = fields[4]; prison.open = fields[5] != 0;
        prison.anya = fields[6]; prison.town_left = fields[7] != 0;
        prison.enter(bits, fields[0], fields[1]);
        return { prison.state, prison.log, prison.anya, prison.town_left, d2d::test::quest_word(bits, Prison::kQuest) };
    }
    if (kind != "talk" && kind != "alert") throw std::invalid_argument("no such case: " + kind);
    want(6);
    d2d::test::set_quest_word(bits, Prison::kQuest, fields[1]);
    prison.state = fields[2]; prison.open = fields[3] != 0; prison.potions = fields[5];
    if (kind == "alert") return { prison.alert(bits, fields[0], fields[4] != 0) };
    const auto messages = prison.talk(bits, fields[0], fields[4] != 0);
    Numbers out{ static_cast<long long>(messages.size()) };
    for (const auto& message : messages) { out.push_back(message.string); out.push_back(message.greet); }
    return out;
}
}  // namespace

int main(int argc, char** argv) try {
    return d2d::test::run_oracle_cases(kCases, answer, argc, argv);
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
