// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Opening the quest log asks for every quest's log state (C->S 0x40, 0x4a4052) and the answer (S->C 0x52, FUN_00546040)
// reaches the client's log, with no act test. The states against game.exe's: quest_log_refresh_cases.inc
// (tools/emu/quest_log_refresh.py). No game data.
#include <act1/andariel.hpp>
#include <act1/burial_grounds.hpp>
#include <act1/cain.hpp>
#include <act1/den.hpp>
#include <act1/tower.hpp>
#include <act2/arcane.hpp>
#include <act2/radament.hpp>
#include <act2/summoner.hpp>
#include <act2/tainted_sun.hpp>
#include <act3/blackened_temple.hpp>
#include <act3/guardian.hpp>
#include <act3/khalim.hpp>
#include <act4/hellforge.hpp>
#include <act4/izual.hpp>
#include <act4/terror.hpp>
#include <act5/eve.hpp>
#include <act5/rescue.hpp>
#include <act5/rite.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <protocol.hpp>
#include <quest.hpp>
#include <world.hpp>
#include <world/quest_records.hpp>   // IWYU pragma: keep

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <exception>
#include <iterator>
#include <variant>
#include <vector>

using namespace d2d::game;
using namespace d2d::rules;

struct Case { int quest, state, log, bits, sent; };
static constexpr Case kCases[] = {
#include "quest_log_refresh_cases.inc"
};

template <typename... Records>
static void put(const Case& row, Records&... records) {
    ((records.kQuest == row.quest ? void((records.state = row.state, records.log = row.log)) : void()), ...);
}

int main() try {
    GameData data;
    World world(&data, -1, -1);
    int differ = 0;
    for (const auto& row : kCases) {
        put(row, world.den, world.burial, world.cain, world.tower, world.andy, world.radament, world.tainted, world.arcane, world.summoner);
        put(row, world.temple, world.guardian, world.izual, world.hellforge, world.terror, world.rescue, world.rite, world.eve);
        QuestBits bits{};
        for (const int bit : { 13, 14 }) if (row.bits >> bit & 1) quest::set(bits, row.quest, bit);
        const int sent = world.current_quest_logs(bits)[std::size_t(row.quest)];
        if (sent != row.sent && ++differ <= 20)
            std::printf("quest %d state %d log %d bits %#x: %d, game.exe %d\n", row.quest, row.state, row.log, unsigned(row.bits), sent, row.sent);
    }
    std::printf("%d of %zu differ\n", differ, std::size(kCases));
    if (differ) return 1;

    // The reported case (#1006): the log moves with no 0x5d, so the client's stays till the log is opened.
    World game(&data, -1, -1);
    static_cast<void>(game.view());
    game.den.state = 3;
    game.den.log = 2;
    game.radament.state = 3;
    game.radament.log = 2;                       // another act's: the 0x52 has it too
    const auto stale = game.view();
    assert(stale.quest_log[std::size_t(DenQuest::kQuest)] == 0);
    game.apply(cmd::UpdateQuests{}, 1000);
    const auto& events = game.actor->events;
    const auto logs = std::ranges::find_if(events, [](const auto& event) { return std::holds_alternative<ev::QuestLogs>(event); });
    if (logs == events.end()) { std::puts("no answer"); return 1; }
    const auto& states = std::get<ev::QuestLogs>(*logs).states;
    if (states[std::size_t(DenQuest::kQuest)] != 2 || states[std::size_t(RadamentQuest::kQuest)] != 2 || game.view().quest_log != states) {
        std::puts("the answer isn't the records' logs");
        return 1;
    }
    // A dead player's log too, and one answer however often it asks.
    game.actor->events.clear();
    game.actor->character.stats.values[d2d::d2s::kLife] = 0;
    game.actor->pmode = game.actor->last_pmode = kModeDD;
    game.den.log = 3;
    Level ground;
    ground.ds1 = d2d::ds1::Map(1, 1, 0, 0);
    game.level = &ground;
    const std::vector<Order> asks(2, Order{ game.actor->id, cmd::UpdateQuests{} });
    if (!game.fight.dead()) { std::puts("the player isn't dead"); return 1; }
    game.tick(asks, 2000, 1960);
    const auto is_answer = [](const auto& event) { return std::holds_alternative<ev::QuestLogs>(event); };
    if (std::ranges::count_if(game.actor->events, is_answer) != 1) { std::puts("the dead get no answer, or more than one"); return 1; }
    // The living's commands go in the order they came: Cain's word on the flail (FUN_005b8060) is in the answer asked for after it.
    World docks(&data, -1, -1);
    Level town;
    town.ds1 = d2d::ds1::Map(1, 1, 0, 0);
    town.npcs.emplace_back().hc_idx = KhalimQuest::kCain;
    docks.level = &town;
    docks.npc_states.resize(1);
    docks.actor->character.stats.values[d2d::d2s::kLife] = 100 << 8;
    docks.khalim.state = 2;
    docks.khalim.log = 7;
    quest::set(docks.quests(), 0xf, 0);
    quest::set(docks.quests(), KhalimQuest::kQuest, 2);
    for (const char* part : { KhalimQuest::kEyeCode, KhalimQuest::kBrainCode, KhalimQuest::kHeartCode, KhalimQuest::kFlailCode })
        docks.actor->character.items.emplace_back().code = part;
    const auto untold = docks.current_quest_logs(docks.quests())[std::size_t(KhalimQuest::kQuest)];
    const std::vector<Order> talk{ Order{ docks.actor->id, cmd::QuestMessage{ 0, KhalimQuest::kFlail } }, Order{ docks.actor->id, cmd::UpdateQuests{} } };
    docks.tick(talk, 2000, 1960);
    const auto told = docks.current_quest_logs(docks.quests())[std::size_t(KhalimQuest::kQuest)];
    const auto answer = std::ranges::find_if(docks.actor->events, is_answer);
    if (answer == docks.actor->events.end()) { std::puts("no answer after Cain's word"); return 1; }
    const auto answered = std::get<ev::QuestLogs>(*answer).states[std::size_t(KhalimQuest::kQuest)];
    std::printf("Khalim's Will: %d untold, %d told, answered %d\n", int(untold), int(told), int(answered));
    if (untold == told || answered != told) { std::puts("the refresh went ahead of Cain's word"); return 1; }
    std::puts("OK: an opened quest log is brought up to date");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_log_refresh: %s\n", error.what());
    return 1;
}
