// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Dragon Talon's start (FUN_005d5970): calc1 - 1 kicks left after the first,
// against game.exe's answers (tools/emu/kick_damage.py). Out of reach game.exe
// refuses the start; d2d keeps no further kick. Made-up rows (test_data.hpp):
// no game data.

#include "../test_data.hpp"

#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <sstream>

using namespace d2d::game;
using d2d::rules::ServerDoFunction;
using d2d::rules::ServerStartFunction;

namespace {

struct KickCase { const char* line; const char* answer; };
#include "../kick_damage_cases.inc"

}  // namespace

int main() try {
    constexpr int kTalon = 1;
    d2d::test::TestData made;
    made.monster(0, "fallen");
    made.skill(0, "Attack").srvdofunc = ServerDoFunction::kAttack;
    auto& talon = made.skill(kTalon, "Dragon Talon");
    talon.srvstfunc = ServerStartFunction::kDragonTalon;
    talon.srvdofunc = ServerDoFunction::kDragonTalon;
    talon.anim = "KK";
    Level field;
    field.id = d2d::rules::level_ids::kBloodMoor;
    field.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    field.walk.assign(80 * 80, 0);
    World world(&made.data, 5, 5);
    world.level = &field;
    auto& fight = world.fight;
    fight.enter(&field);
    fight.skill_level = [](int) { return 1; };
    fight.monsters.clear();
    auto& monster = fight.monsters.emplace_back();
    monster.type = 0; monster.id = 90;
    monster.hit_points = 1000 << 8;
    auto& kicker = *world.actor;
    kicker.player.x = kicker.player.y = 4.1f;
    kicker.character.stats.values[d2d::d2s::kLife] = 100 << 8;
    kicker.character.stats.values[d2d::d2s::kMana] = 100 << 8;
    int checked = 0;
    for (const auto& [line, answer] : kStartCases) {
        int level = 0, target = 0, reach = 0, kicks = 0, count = 0;
        std::istringstream(line) >> level >> target >> reach >> kicks;
        std::istringstream(answer) >> count;
        if (!target) continue;                  // no target: game.exe refuses, d2d's client never asks without one
        talon.calc[0].code = { { d2d::rules::Calc::Const, kicks } };
        monster.unit.x = reach ? 4.5f : 12.1f;
        monster.unit.y = 4.1f;
        kicker.attack_skill = kTalon;
        kicker.attack_mon = 0;
        kicker.attack_player = -1;
        kicker.kicks_left = 0;
        kicker.hit_records = {};
        static_cast<void>(fight.start_swing(1000, false));
        assert(kicker.swing_skill == kTalon);
        assert(kicker.kicks_left == (reach ? count : 0));
        ++checked;
    }
    assert(checked > 0);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_talon_start: %s\n", error.what());
    return 1;
}
