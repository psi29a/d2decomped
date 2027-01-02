// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Seven Tombs against game.exe's own functions (Quests/a2q6.cpp,
// tools/emu/quest_tombs_steps.py): the join, the chain, the talks, the
// balloons, the log, and in a World the orifice, the staff's party, Tyrael's
// credit and the stairs that go through their room's warp. No game data.
//   test_quest_tombs_steps CASES   d2d's answers, to diff with the oracle's
// What d2d does otherwise is left out of the frozen cases
// (docs/research/re/quest-oracles-verified.md).
#include <act2/arcane.hpp>
#include <act2/radament.hpp>
#include <act2/seven_tombs.hpp>
#include <act2/summoner.hpp>
#include <act2/tainted_sun.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <protocol.hpp>
#include <quest.hpp>
#include <quest_case.hpp>
#include <quest_party.hpp>
#include <world.hpp>
#include <world/events.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <memory>
#include <span>
#include <stdexcept>
#include <string>
#include <variant>
#include <vector>

using namespace d2d::game;
using Tombs = d2d::rules::SevenTombsQuest;
using d2d::test::Numbers;
namespace ids = d2d::rules::level_ids;

namespace {
constexpr int kStaffQuest = 10, kRadamentQuest = 7, kActThree = 2;
constexpr std::array<const char*, 3> kParts{ "hst", "vip", "msf" };
constexpr d2d::test::OracleCase kCases[] = {
#include "../quest_tombs_steps_cases.inc"
};

d2d::d2s::Item part(const char* code) {
    d2d::d2s::Item item;
    item.code = code;
    item.location = d2d::d2s::item_location::kStored;
    item.panel = d2d::d2s::item_panel::kInventory;
    return item;
}

Npc& put_object(Level& level, int operate_fn) {
    auto& object = level.npcs.emplace_back();
    object.root = "objects";
    object.operate_fn = operate_fn;
    object.x = object.y = 10;
    return object;
}

bool sent_panel(const World::Player& player, int kind) {
    return std::ranges::any_of(player.events, [&](const auto& event) {
        const auto* result = std::get_if<ev::ServiceResult>(&event);
        return result && result->kind == kind;
    });
}

Numbers orifice(int mode, bool in_hand, bool staff) {
    d2d::test::QuestParty party(kStaffQuest, { ids::kFirstTalRashasTomb, ids::kFirstTalRashasTomb, ids::kFirstTalRashasTomb });
    auto& world = party.world;
    auto& player = *party.players[0];
    put_object(party.levels[0], d2d::rules::operate_fn::kOrifice);
    if (mode) world.operated[{ world.level, 0 }] = 0;
    if (in_hand) player.held = part("hp1");
    if (staff) player.character.items.push_back(part("hst"));
    world.operate(0, 1000);
    return { mode == 0 && world.operated.contains({ world.level, 0 }), player.voice_until != 0, sent_panel(player, 0) };
}

Numbers staff(std::span<const int> fields) {
    d2d::test::QuestParty party(kStaffQuest, { fields[4], fields[9], fields[14] });
    auto& world = party.world;
    party.test.data.missiles["horadricstaff"].range = fields[0];
    put_object(party.levels[0], d2d::rules::operate_fn::kOrifice);
    world.operated[{ world.level, 0 }] = 0;
    world.tombs.timer_started = fields[1] != 0;
    for (std::size_t index = 0; index < 3; ++index) {
        const auto player = fields.subspan(2 + 5 * index, 5);
        party.set(index, player[0], player[3]);
        for (std::size_t bit = 0; bit < kParts.size(); ++bit)
            if (player[1] >> bit & 1) party.players[index]->character.items.push_back(part(kParts[bit]));
    }
    // The staff in the hand; the case's own, if any, is that one.
    auto& placer = *party.players[0];
    std::erase_if(placer.character.items, [](const auto& item) { return item.code == "hst"; });
    placer.held = part("hst");
    placer.held->id = 5;
    world.object_item(cmd::ObjectItem{ .npc = 0, .item = 5, .place = true }, 1000);
    Numbers out{ fields[1] ? 0 : world.tombs.open_in, world.tombs.staff_placed };
    for (std::size_t index = 0; index < 3; ++index) {
        int left = 0;
        world.act_as(*party.players[index]);
        for (std::size_t bit = 0; bit < kParts.size(); ++bit) left |= int(world.carries(kParts[bit])) << bit;
        out.push_back(party.word(index));
        out.push_back(left);
    }
    return out;
}

Numbers tyrael(std::span<const int> fields) {
    d2d::test::QuestParty party(Tombs::kQuest, { fields[3], fields[6], fields[9] });
    auto& world = party.world;
    world.tombs.open = fields[0] != 0;
    world.tombs.tyrael_portal = fields[1] != 0;
    for (std::size_t index = 0; index < 3; ++index) {
        party.set(index, fields[2 + 3 * index], fields[4 + 3 * index]);
        party.players[index]->character.header.progression = 0;
    }
    world.act2_said(Tombs::kTyrael, Tombs::kTyraelLine);
    Numbers out{ world.tombs.state, world.tombs.tyrael_portal };
    for (std::size_t index = 0; index < 3; ++index) {
        out.push_back(party.word(index));
        out.push_back(party.players[index]->character.header.progression >= kActThree);
    }
    return out;
}

// The stairs in a room whose units, newest first, are of these types: the
// warp taken, by its place among them.
Numbers stairs(std::span<const int> types) {
    constexpr int kFrom = 80, kFirst = 90, kWarp = 5;
    d2d::test::QuestParty party(Tombs::kQuest, { kFrom, kFrom, kFrom });
    auto& world = party.world;
    auto& from = party.levels[0];
    from.rooms.push_back({ .x = 0, .y = 0, .width = 20, .height = 20 });
    put_object(from, d2d::rules::operate_fn::kSewerStairs);
    for (std::size_t back = types.size(); back-- > 0;) {                         // made oldest first
        if (types[back] != kWarp) continue;
        const int into = kFirst + int(back);
        auto& reached = *(party.test.data.levels[into] = std::make_unique<Level>());
        reached.id = into;
        reached.ds1 = d2d::ds1::Map(20, 20, 1, 1);
        reached.walk.assign(std::size_t(100 * 100), 0);
        reached.warps.push_back({ .x = 4, .y = 4, .destination = kFrom, .exit_x = 0, .exit_y = 0, .unit_x = 4.5f, .unit_y = 4.5f });
        from.warps.push_back({ .x = 6, .y = 6, .destination = into, .exit_x = 0, .exit_y = 0, .unit_x = 6.5f, .unit_y = 6.5f });
    }
    world.set_door_mode(0, 2, 0);
    world.operate(0, 1000);
    const int reached = world.level_of(*party.players[0])->id;
    return { reached != kFrom, reached == kFrom ? 0 : reached - kFirst };
}

// What an NPC has to say of this quest among the act's.
Numbers talk(std::span<const int> fields) {
    d2d::test::QuestParty party(Tombs::kQuest, { ids::kLutGholein, ids::kLutGholein, ids::kLutGholein });
    auto& world = party.world;
    party.set(0, fields[1], -1);
    world.tombs.state = fields[2];
    d2d::rules::quest::set(world.game_bits, d2d::rules::ArcaneQuest::kQuest, 13, fields[3] != 0);
    d2d::rules::quest::set(world.game_bits, d2d::rules::SummonerQuest::kQuest, 13, fields[4] != 0);
    world.tombs.tyrael_talks = fields[5] != 0;
    if (fields[6]) world.tombs.rewarded.add(party.players[0]->id);
    std::vector<d2d::rules::QuestMsg> messages;
    world.act2_talk(messages, fields[0], true);
    std::erase_if(messages, [](const auto& message) {
        return std::ranges::none_of(Tombs::kBlocks, [&](const auto& block) { return std::ranges::contains(block, message.string, &Tombs::E::string); });
    });
    Numbers out{ static_cast<long long>(messages.size()) };
    for (const auto& message : messages) { out.push_back(message.string); out.push_back(message.greet); }
    return out;
}

// What everyone gets as a talk closes.
Numbers closed(std::span<const int> fields) {
    d2d::test::QuestParty party(Tombs::kQuest, { ids::kLutGholein, ids::kLutGholein, ids::kLostCity });
    auto& world = party.world;
    for (std::size_t index = 0; index < 3; ++index) party.set(index, fields[5 + index], -1);
    world.tombs.jerhyn_pending = fields[1] != 0;
    world.tombs.tyrael_pending = fields[2] != 0;
    world.tombs.reward_pending = fields[3] != 0;
    world.tombs.state = fields[4];
    world.act2_talk_closed(fields[0]);
    return { world.tombs.log, party.word(0), party.word(1), party.word(2) };
}

// Jerhyn's 430 heard with the three records so.
Numbers jerhyn(std::span<const int> fields) {
    d2d::test::QuestParty party(Tombs::kQuest, { ids::kLutGholein, ids::kLutGholein, ids::kLutGholein });
    auto& world = party.world;
    world.tainted.state = fields[0]; world.tainted.open = fields[1] != 0;
    world.arcane.state = fields[2]; world.arcane.open = fields[3] != 0;
    world.tombs.state = fields[4]; world.tombs.open = fields[5] != 0;
    world.act2_said(Tombs::kJerhyn, Tombs::kStart);
    return { world.tombs.state, world.arcane.state };
}

// The game's first join with these flags (World::act2_join).
Numbers joined(std::span<const int> fields) {
    d2d::test::QuestParty party(Tombs::kQuest, { ids::kLutGholein, ids::kLutGholein, ids::kLutGholein });
    auto& world = party.world;
    constexpr std::array kQuests{ d2d::rules::RadamentQuest::kQuest, d2d::rules::TaintedSunQuest::kQuest, d2d::rules::ArcaneQuest::kQuest, Tombs::kQuest, kStaffQuest };
    for (std::size_t index = 0; index < kQuests.size(); ++index) d2d::test::set_quest_word(world.quests(), kQuests[index], fields[index]);
    world.act2_join();
    return { world.radament.state, world.tainted.state, world.arcane.state, world.tombs.state };
}

Numbers init() {
    Tombs tombs;
    Numbers out{ tombs.state, tombs.log };
    d2d::rules::QuestBits bits{};
    d2d::rules::quest::set(bits, kRadamentQuest, 0);
    // The base is one past the state its log is over from: the line is 0xc from state 3 on.
    tombs.log = 3;
    while (tombs.log_state(bits) == 3) ++tombs.state;
    out.push_back(tombs.state + 1);
    out.push_back(Tombs::kQuest);
    return out;
}

Numbers answer(const std::string& kind, std::span<const int> fields) {
    const auto want = [&](std::size_t count) { if (fields.size() != count) throw std::invalid_argument("a case of " + kind); };
    if (kind == "init") return init();
    if (kind == "block") { want(1); return d2d::test::block_row(Tombs::kBlocks, fields[0]); }
    if (kind == "orifice") { want(3); return orifice(fields[0], fields[1] != 0, fields[2] != 0); }
    if (kind == "staff") { want(17); return staff(fields); }
    if (kind == "tyrael") { want(11); return tyrael(fields); }
    if (kind == "stairs") return stairs(fields);
    if (kind == "closed") { want(8); return closed(fields); }
    if (kind == "jerhyn") { want(6); return jerhyn(fields); }
    if (kind == "joined") { want(5); return joined(fields); }
    Tombs tombs;
    d2d::rules::QuestBits bits{};
    if (kind == "join") {
        want(2);
        d2d::test::set_quest_word(bits, Tombs::kQuest, fields[0]);
        d2d::test::set_quest_word(bits, kStaffQuest, fields[1]);
        tombs.join(bits);
        return { tombs.state, tombs.log, tombs.later, tombs.staff_placed, tombs.tyrael_done, d2d::test::quest_word(bits, kStaffQuest) };
    }
    if (kind == "chain") {
        want(2);
        tombs.state = fields[0];
        tombs.open = fields[1] != 0;
        const bool passed = tombs.chain();
        return { tombs.state, passed };
    }
    if (kind == "talk") { want(7); return talk(fields); }
    if (kind == "alert") {
        want(6);
        d2d::test::set_quest_word(bits, Tombs::kQuest, fields[1]);
        tombs.state = fields[2];
        tombs.open = fields[3] != 0;
        tombs.duriel_dead = fields[4] != 0;
        tombs.tyrael_portal = fields[5] != 0;
        return { tombs.alert(bits, fields[0]) };
    }
    if (kind != "log") throw std::invalid_argument("no such case: " + kind);
    want(5);
    d2d::test::set_quest_word(bits, Tombs::kQuest, fields[0]);
    d2d::rules::quest::set(bits, kRadamentQuest, 0, fields[1] != 0);
    tombs.state = fields[2];
    tombs.log = fields[3];
    tombs.open = fields[4] != 0;
    return { tombs.log_state(bits) };
}
}  // namespace

int main(int argc, char** argv) try {
    return d2d::test::run_oracle_cases(kCases, answer, argc, argv);
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
