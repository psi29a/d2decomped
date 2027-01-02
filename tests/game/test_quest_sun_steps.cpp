// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Tainted Sun against game.exe's own functions (Quests/a2q3.cpp,
// tools/emu/quest_sun_steps.py): the join, the talks, the balloons, the level
// changes, the sky, and with three players in a World the altar: who is
// credited, the amulets, the gold and the quest seed. No game data.
//   test_quest_sun_steps CASES   d2d's answers, to diff with the oracle's
// What d2d does otherwise is left out of the frozen cases
// (docs/research/re/quest-oracles-verified.md).
#include <act2/arcane.hpp>
#include <act2/tainted_sun.hpp>
#include <d2s_items.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <object_ids.hpp>
#include <quest.hpp>
#include <quest_case.hpp>
#include <quest_party.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

using namespace d2d::game;
using Sun = d2d::rules::TaintedSunQuest;
using d2d::test::Numbers;
namespace ids = d2d::rules::level_ids;

namespace {
constexpr int kStaffQuest = 10;
constexpr d2d::test::OracleCase kCases[] = {
#include "../quest_sun_steps_cases.inc"
};

void carry(World::Player& player, std::string_view code) {
    d2d::d2s::Item item;
    item.code = code;
    player.character.items.push_back(std::move(item));
}

Numbers altar(std::span<const int> fields) {
    d2d::test::QuestParty party(Sun::kQuest, { fields[8], fields[14], fields[20] });
    auto& world = party.world;
    for (const char* code : { "vip", "gld" }) party.test.data.rules.item_info[code].flippy = "flp";   // none: it does not lie on the floor
    for (auto& level : party.levels) level.rooms.push_back({ .x = 0, .y = 0, .width = 20, .height = 20 });
    for (std::size_t index = 0; index < 3; ++index) {
        const auto player = fields.subspan(4 + 6 * index, 6);
        party.set(index, player[0], player[5]);
        world.act_as(*party.players[index]);
        d2d::rules::quest::set(world.quests(), kStaffQuest, 0, player[1] != 0);
        if (player[2]) carry(*party.players[index], "vip");
        if (player[3]) carry(*party.players[index], "hst");
        party.players[index]->player.x = party.players[index]->player.y = 10;
    }
    party.lead();
    auto& stone = party.levels[0].npcs.emplace_back();
    stone.root = "objects";
    stone.object_id = Sun::kAltar;
    stone.operate_fn = d2d::rules::operate_fn::kSunAltar;
    stone.x = stone.y = 10;
    world.tainted.used = fields[0] != 0;
    world.tainted.open = fields[1] != 0;
    world.fight.spawning.quests.low = std::uint32_t(fields[2]);
    world.fight.spawning.quests.high = std::uint32_t(fields[3]);
    world.operate(0, 1000);
    const bool used = world.operated.contains({ world.level, 0 });
    const auto dropped = [&](std::string_view code) {
        return std::ranges::count_if(world.loot.ground, [&](const auto& drop) { return drop.item.code == code; });
    };
    return { used, !used && party.players[0]->voice_until != 0, dropped("vip"), dropped("gld"), world.fight.spawning.quests.low, world.fight.spawning.quests.high,
             world.tainted.state, d2d::rules::quest::bit(world.game_bits, Sun::kQuest, 13), party.word(0), party.word(1), party.word(2) };
}

// The act's sky for a player there, the quest's darkness on or off: the change, if any.
Numbers sky(bool dark, int act) {
    const int town = ids::kActTowns[std::size_t(act)];
    d2d::test::QuestParty party(Sun::kQuest, { town, town, town });
    auto& world = party.world;
    world.tainted.dark = dark;
    constexpr int kUnset = 4;
    world.day.phase = kUnset;
    world.day.eclipse = !dark && act == 1;
    world.act2_tick();
    if (world.day.phase == kUnset) return { 0, 0, 0 };
    return { 1, world.day.phase, world.day.eclipse };
}

Numbers init() {
    Sun sun;
    Numbers out{ sun.state, sun.log };
    // The base is the state its log is over from.
    const d2d::rules::QuestBits none{};
    sun.log = 3;
    while (sun.log_state(none) == 3) ++sun.state;
    out.push_back(sun.state);
    // The record its chain passes on to, when a thanks ends it.
    d2d::test::QuestParty party(Sun::kQuest, { ids::kLutGholein, ids::kLutGholein, ids::kLutGholein });
    party.set(0, 1 << 1 | 1 << 13, -1);
    party.world.tainted.state = 4;
    party.world.act2_said(Sun::kDrognan, 371);
    out.push_back(party.world.arcane.state == 1 ? 0xb : 0);
    out.push_back(Sun::kQuest);
    return out;
}

Numbers enter(std::span<const int> fields) {
    const int from = fields[0], into = fields[1];
    d2d::test::QuestParty party(Sun::kQuest, { from, from, from });
    auto& world = party.world;
    auto& sun = world.tainted;
    const int player = party.players[0]->id;
    sun.state = fields[2];
    sun.open = fields[3] != 0;
    if (fields[4]) sun.dark_in = 5;
    if (fields[5]) sun.rewarded.add(player);
    world.fight.spawning.quests.low = std::uint32_t(fields[6]);
    world.fight.spawning.quests.high = std::uint32_t(fields[7]);
    Level left{}, reached{};
    left.id = from;
    reached.id = into;
    world.act2_enter(left, reached);
    const auto& seed = world.fight.spawning.quests;
    return { sun.state, fields[4] ? 0 : std::max(sun.dark_in, 0), sun.rewarded.has(player), seed.low, seed.high };
}

// What everyone gets as one hears Drognan's 348, or as the sun goes out.
Numbers marks(const std::string& kind, std::span<const int> fields) {
    d2d::test::QuestParty party(Sun::kQuest, { ids::kLutGholein, ids::kLutGholein, ids::kLostCity });
    auto& world = party.world;
    auto& sun = world.tainted;
    for (std::size_t index = 0; index < 3; ++index) party.set(index, fields[2 + index], -1);
    sun.state = fields[0];
    Numbers out;
    if (kind == "told") {
        sun.open = fields[1] != 0;
        world.act2_said(Sun::kDrognan, Sun::kTold);
        out = { sun.state };
    } else {
        sun.dark = fields[1] != 0;
        sun.dark_in = 0;
        world.act2_quest_step();
        out = { sun.state, sun.log, sun.dark };
    }
    for (std::size_t index = 0; index < 3; ++index) out.push_back(party.word(index));
    return out;
}

Numbers answer(const std::string& kind, std::span<const int> fields) {
    const auto want = [&](std::size_t count) { if (fields.size() != count) throw std::invalid_argument("a case of " + kind); };
    if (kind == "init") return init();
    if (kind == "block") { want(1); return d2d::test::block_row(Sun::kBlocks, fields[0]); }
    if (kind == "altar") { want(22); return altar(fields); }
    if (kind == "told" || kind == "dark") { want(5); return marks(kind, fields); }
    if (kind == "sky") { want(2); return sky(fields[0] != 0, fields[1]); }
    if (kind == "enter") { want(8); return enter(fields); }
    Sun sun;
    d2d::rules::QuestBits bits{}, game_bits{};
    if (kind == "join") {
        want(1);
        d2d::test::set_quest_word(bits, Sun::kQuest, fields[0]);
        sun.join(bits, game_bits);
        return { sun.state, sun.log, sun.dark, d2d::rules::quest::bit(game_bits, Sun::kQuest, 13) };
    }
    if (kind == "alert") {
        want(3);
        d2d::test::set_quest_word(bits, Sun::kQuest, fields[1]);
        sun.state = fields[2];
        return { sun.alert(bits, fields[0]) };
    }
    if (kind != "talk") throw std::invalid_argument("no such case: " + kind);
    want(5);
    d2d::test::set_quest_word(bits, Sun::kQuest, fields[1]);
    sun.state = fields[2];
    sun.open = fields[3] != 0;
    if (fields[4]) sun.rewarded.add(1);
    const auto messages = sun.talk(bits, fields[0], 1);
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
