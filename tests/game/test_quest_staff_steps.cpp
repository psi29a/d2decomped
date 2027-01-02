// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Horadric Staff against game.exe's own functions (Quests/a2q2.cpp,
// tools/emu/quest_staff_steps.py): Cain's pick (FUN_00599590), lines
// (FUN_00599910) and hearing (FUN_005997f0), the log (FUN_0059e630), the
// record's part counts (FUN_0059e850, FUN_0059e970, FUN_0059e5c0) and, with
// three players in a World, the chests (FUN_00599c10, FUN_00599cf0,
// FUN_00599df0). No game data.
//   test_quest_staff_steps CASES   d2d's answers, to diff with the oracle's
#include <act2/horadric_staff.hpp>
#include <act2/seven_tombs.hpp>
#include <d2s_items.hpp>
#include <level_ids.hpp>
#include <quest.hpp>
#include <quest_case.hpp>
#include <quest_party.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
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
using Staff = d2d::rules::HoradricStaffQuest;
using d2d::test::Numbers;
namespace ids = d2d::rules::level_ids;
namespace quest = d2d::rules::quest;

namespace {
constexpr int kActOne = 7, kSummoner = 14, kPlayer = 1;
constexpr d2d::test::OracleCase kCases[] = {
#include "../quest_staff_steps_cases.inc"
};

// The oracle's ITEMS: scroll, shaft, Cube, amulet, staff from bit 0 up.
constexpr const char* kCodes[] = { "tr1", "msf", "box", "vip", "hst" };
// The case's ITEMS mask as d2d's flags.
Staff::Items carried(int mask) {
    return { (mask & 1) != 0, (mask & 2) != 0, (mask & 4) != 0, (mask & 8) != 0, (mask & 16) != 0 };
}

// A record with these counts: amulets, shafts, Cubes.
Staff counted(std::span<const int> counts) {
    Staff staff;
    staff.amulets = counts[0];
    staff.shafts = counts[1];
    staff.cubes = counts[2];
    return staff;
}

// A player's bits with quest 10's flags.
d2d::rules::QuestBits bits_of(int flags) {
    d2d::rules::QuestBits bits{};
    d2d::test::set_quest_word(bits, Staff::kQuest, flags);
    return bits;
}

// OperateFn MODE (FLAGS ITEMS)x3 LOW HIGH AM SH CU SHAFT_DROPPED CUBE_DROPPED.
Numbers chest(std::span<const int> fields) {
    d2d::test::QuestParty party(Staff::kQuest, { ids::kLutGholein, ids::kLutGholein, ids::kLutGholein });
    auto& world = party.world;
    for (const char* code : { "tr1", "msf", "box", "gld" }) party.test.data.rules.item_info[code].flippy = "flp";   // none: it does not lie on the floor
    for (auto& level : party.levels) level.rooms.push_back({ .x = 0, .y = 0, .width = 20, .height = 20 });
    for (std::size_t index = 0; index < 3; ++index) {
        party.set(index, fields[2 + 2 * index], -1);
        for (std::size_t part = 0; part < std::size(kCodes); ++part)
            if ((fields[3 + 2 * index] >> part & 1) != 0) {
                d2d::d2s::Item item;
                item.code = kCodes[part];
                party.players[index]->character.items.push_back(std::move(item));
            }
        party.players[index]->player.x = party.players[index]->player.y = 10;
    }
    party.lead();
    auto& object = party.levels[0].npcs.emplace_back();
    object.root = "objects";
    object.operate_fn = fields[0];
    object.x = object.y = 10;
    world.staff = counted(fields.subspan(10, 3));
    world.staff.shaft_dropped = fields[13] != 0;
    world.staff.cube_dropped = fields[14] != 0;
    world.fight.spawning.quests.low = std::uint32_t(fields[8]);
    world.fight.spawning.quests.high = std::uint32_t(fields[9]);
    const bool shut = fields[1] == 0;
    if (!shut) world.operated[{ world.level, 0 }] = 500;
    world.operate(0, 1000);
    // How many of `code` lie on the floor.
    const auto dropped = [&](std::string_view code) {
        return std::ranges::count_if(world.loot.ground, [&](const auto& drop) { return drop.item.code == code; });
    };
    const std::string_view part = fields[0] == Staff::kScrollChest ? "tr1" : fields[0] == Staff::kShaftChest ? "msf" : "box";
    for (const auto& drop : world.loot.ground)
        if (drop.item.code == "msf" && !drop.item.identified) throw std::logic_error("an unidentified shaft");
    return { shut && world.operated.contains({ world.level, 0 }), dropped(part), dropped("gld"), world.fight.spawning.quests.low,
             world.fight.spawning.quests.high, world.staff.amulets, world.staff.shafts, world.staff.cubes, world.staff.shaft_dropped,
             world.staff.cube_dropped };
}

// d2d's answer to one case line.
Numbers answer(const std::string& kind, std::span<const int> fields) {
    const auto want = [&](std::size_t count) { if (fields.size() != count) throw std::invalid_argument("a case of " + kind); };
    if (kind == "pick") {
        want(2);
        const auto found = Staff::pick(bits_of(fields[0]), carried(fields[1]));
        return { found.news, found.block < 0 ? 255 : found.block };
    }
    if (kind == "talk") {
        want(4);
        Staff staff;
        if (fields[3] != 0) staff.rewarded.add(kPlayer);
        const auto messages = staff.talk(bits_of(fields[1]), fields[0], carried(fields[2]), kPlayer);
        Numbers out{ static_cast<long long>(messages.size()) };
        for (const auto& message : messages) { out.push_back(message.string); out.push_back(message.greet); }
        return out;
    }
    if (kind == "said") {
        want(3);
        Staff staff;
        auto bits = bits_of(fields[2]);
        const bool taken = staff.said(bits, fields[0], fields[1], kPlayer);
        return { taken, staff.rewarded.has(kPlayer), d2d::test::quest_word(bits, Staff::kQuest) };
    }
    if (kind == "log") {
        want(10);
        auto bits = bits_of(fields[0]);
        quest::set(bits, kActOne, 0, fields[1] != 0);
        quest::set(bits, kSummoner, 0, fields[2] != 0);
        auto staff = counted(fields.subspan(6, 3));
        staff.shaft_dropped = fields[4] != 0;
        staff.cube_dropped = fields[5] != 0;
        return { staff.log_state(bits, carried(fields[3]), fields[9] != 0) };
    }
    if (kind == "join") {
        want(7);
        auto bits = bits_of(fields[0]);
        auto staff = counted(fields.subspan(4, 3));
        staff.join(bits, carried(fields[1]), fields[2] == 0 || fields[3] != 0);   // as World::act2_join asks
        return { d2d::test::quest_word(bits, Staff::kQuest), staff.amulets, staff.shafts, staff.cubes };
    }
    if (kind == "more") {
        want(4);
        auto staff = counted(fields.subspan(1, 3));
        staff.count(carried(fields[0]));
        return { staff.amulets, staff.shafts, staff.cubes };
    }
    if (kind == "made") {
        want(3);
        auto staff = counted(fields);
        staff.made();
        return { staff.amulets, staff.shafts, staff.cubes };
    }
    if (kind != "chest") throw std::invalid_argument("no such case: " + kind);
    want(15);
    return chest(fields);
}

// The Seven Tombs closed for the host: a join no longer unshows a lost part.
void join_after_the_tombs() {
    d2d::test::QuestParty party(Staff::kQuest, { ids::kLutGholein, ids::kLutGholein, ids::kLutGholein });
    auto& world = party.world;
    quest::set(world.quests(), d2d::rules::SevenTombsQuest::kQuest, 0);
    quest::set(world.quests(), Staff::kQuest, 5);
    world.act2_join();
    assert(quest::bit(world.quests(), Staff::kQuest, 5));
}
}  // namespace

// The frozen cases against d2d, or a case file's answers.
int main(int argc, char** argv) try {
    if (argc <= 1) join_after_the_tombs();
    return d2d::test::run_oracle_cases(kCases, answer, argc, argv);
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
