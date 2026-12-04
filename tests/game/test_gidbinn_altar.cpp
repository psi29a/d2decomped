// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Gidbinn's altar (object 252, OperateFn 31 FUN_005b9b40) reads its own
// mode and bits 0, 7, 8 and the record's +9, not data +0x2c (the stand's):
// a player who handed the Gidbinn in (bit 6) can use it again while bits 7
// and 8 are clear. Its InitFn 25 (0x5b9af7) puts it in mode 2 only with a3q3
// shut for the game (FUN_00544410 at the join: +9 clear). No game data.
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <object_ids.hpp>
#include <quests.hpp>
#include <quests_act3.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>

using namespace d2d::game;
using d2d::rules::BladeQuest;

int main() try {
    {
        d2d::rules::QuestBits bits{};
        d2d::rules::quest::set(bits, BladeQuest::kQuest, 6);         // handed in, no ring nor mercenary yet
        BladeQuest blade;
        blade.join(bits, false);
        assert(blade.stand_done && blade.state == 5);
        const bool used = blade.use_altar(bits);                       // the stand's +0x2c doesn't shut it
        assert(used);
        d2d::rules::quest::set(bits, BladeQuest::kQuest, 7);
        BladeQuest merc_taken;
        merc_taken.join(bits, false);
        const bool refused = !merc_taken.use_altar(bits);              // bit 7: the flourish
        assert(refused);
    }
    GameData data;
    Level jungle;
    jungle.id = BladeQuest::kFlayerJungle;
    jungle.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    jungle.walk.assign(std::size_t(8 * 5) * std::size_t(8 * 5), 0);
    auto& altar = jungle.npcs.emplace_back();
    altar.root = "objects"; altar.mode = "NU"; altar.operate_fn = d2d::rules::operate_fn::kGidbinnAltar;
    altar.x = 3; altar.y = 3;
    for (const bool shut : { false, true }) {
        World world(&data, -1, -1);
        world.level = &jungle;
        world.closed_at_join[std::size_t(BladeQuest::kQuest)] = shut;
        world.act3_join();
        assert(world.blade.open == !shut);
        world.init_new_objects();
        const auto made = world.doors.find({ &jungle, 0 });
        assert(shut ? made != world.doors.end() && made->second.mode == 2 : made == world.doors.end());
    }
    std::puts("OK: the Gidbinn's altar goes by its own mode and +9, not the stand's +0x2c");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_gidbinn_altar: %s\n", error.what());
    return 1;
}
