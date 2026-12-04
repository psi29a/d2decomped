// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Ormus and the Gidbinn stand (a3q3), no game data: taking the Gidbinn
// (data +7, 0x5b92cd), his talk's close (+6, 0x5b8cb1), his think's walk
// from over 3 off (FUN_005e7130 -> FUN_005b9ca0), mode 8 there and
// FUN_005b9cd0: the stand (251) to mode 1, event 1 FrameCnt1 + 1 frames on
// to mode 2, data +0x2c 2; a new game's stand starts in mode 2 (InitFn 39,
// FUN_005b9d40).
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <object_ids.hpp>
#include <quests.hpp>
#include <quests_act3.hpp>
#include <rules.hpp>
#include <town_npcs.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;
using d2d::rules::BladeQuest;

int main() try {
    // The think: Ormus with a spot walks there from over 3 off; within, mode 8 and the step.
    {
        d2d::rules::NpcBrain brain;
        d2d::rules::Rng seed{ 7 };
        const auto think = [&](int x, int y, int class_id) {
            return d2d::rules::npc_think(brain, seed, {}, x, y, class_id, 0, 1, {}, false, nullptr, std::pair{ 100, 100 });
        };
        const auto homed = think(90, 90, BladeQuest::kOrmus);           // the first think homes (FUN_005e6800)
        assert(homed.kind == d2d::rules::NpcAct::Kind::stand);
        const auto walk_there = think(90, 90, BladeQuest::kOrmus);
        assert(walk_there.kind == d2d::rules::NpcAct::Kind::walk && walk_there.x == 100 && walk_there.y == 100 && !walk_there.quest_step);
        const auto there = think(97, 100, BladeQuest::kOrmus);         // 3 off (FUN_005dc5c0)
        assert(there.kind == d2d::rules::NpcAct::Kind::mode && there.mode == 8 && there.quest_step);
        const auto other = think(90, 90, BladeQuest::kOrmus + 1);       // another class: no spot
        assert(!other.quest_step);
    }

    GameData data;
    Level docks;
    docks.id = BladeQuest::kDocks;
    docks.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    docks.walk.assign(std::size_t(8 * 5) * std::size_t(8 * 5), 0);
    auto& stand = docks.npcs.emplace_back();
    stand.root = "objects"; stand.mode = "NU"; stand.object_id = d2d::rules::object_ids::kGidbinnStand;
    stand.x = 2; stand.y = 3; stand.op_frames = 10; stand.mode2 = true;
    {
        World world(&data, -1, -1);
        world.level = &docks;
        auto& bits = world.quests();
        d2d::rules::QuestBits game_bits{};
        d2d::rules::quest::set(bits, BladeQuest::kQuest, 5);              // carried
        const auto heard = world.blade.said(bits, game_bits, BladeQuest::kOrmus, BladeQuest::kOrmusTakes, true, 0);
        assert(heard.takes_gidbinn);
        world.gidbinn_stand(0);
        assert(world.ormus_walk.level == nullptr);                        // not till his talk closes
        world.blade.talk_closed(bits, BladeQuest::kOrmus, false);
        world.gidbinn_stand(0);
        assert(world.ormus_walk.level == &docks && world.ormus_walk.x == 10 && world.ormus_walk.y == 15);
        // Split levels: another level's turn (no stand there) leaves the walk be, and an
        // arrival on the Docks waits for the Docks' turn.
        Level elsewhere;
        elsewhere.id = BladeQuest::kFlayerJungle;
        world.level = &elsewhere;
        world.ormus_at = &docks;                                          // his think's step came, on the Docks
        world.gidbinn_stand(50);
        assert(world.ormus_walk.level == &docks && world.ormus_at == &docks && world.blade.to_stand);
        world.level = &docks;
        world.gidbinn_stand(100);
        const auto mode = [&] { return world.doors.at({ &docks, 0 }).mode; };
        assert(mode() == 1 && world.blade.stand_done && !world.blade.to_stand && world.ormus_walk.level == nullptr && world.ormus_at == nullptr);
        world.gidbinn_stand(100 + 11 * kTickMs - 1);
        assert(mode() == 1);
        world.gidbinn_stand(100 + 11 * kTickMs);
        assert(mode() == 2);
    }
    {
        World later(&data, -1, -1);                                       // a later game, bit 6: the stand made in mode 2
        later.level = &docks;
        d2d::rules::quest::set(later.quests(), BladeQuest::kQuest, 6);
        later.blade.join(later.quests(), false);
        later.init_new_objects();
        assert(later.doors.at({ &docks, 0 }).mode == 2);
    }
    std::puts("OK: Ormus walks the Gidbinn to its stand, which goes to mode 1 then 2");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_ormus_stand: %s\n", error.what());
    return 1;
}
