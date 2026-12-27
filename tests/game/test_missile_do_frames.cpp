// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The frames of a missile's life its server do acts on, through the real Fight::missile_tick: each counts
// FUN_0064a3b0's frames passed, 0 on its first run (d2d's age 1). The frames and Blizzard's spots are
// game.exe's own (tools/emu/missile_do_frames.py inc) on the same made-up row values, for do 10, 14, 15, 25,
// 26, 27, 28, 29 and 33.
// Zero-MPQ regression test using d2d::test::TestData (made-up rows, so it runs in CI).

#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <string>
#include <utility>

using namespace d2d::game;

namespace {
struct Act { int srv_do, passed, to_x, to_y; };
constexpr Act kActs[] = {
#include <missile_do_frames_cases.inc>
};
}  // namespace

// A standing missile of each do over its whole Range, its effect watched frame by frame against game.exe's.
int main() try {
    d2d::test::TestData test;
    const auto constant = [](int value) { return d2d::rules::Calc{ { { d2d::rules::Calc::Const, value } } }; };
    auto& skill = test.skill(1, "Made Up");
    skill.calc[0] = constant(5);                                     // do 10 / 25's radius
    skill.calc[1] = constant(4);                                     // and how often
    skill.aurarange = constant(10);
    skill.auralen = constant(100);
    skill.aurastate = skill.auratarget = "terror";
    test.state("terror", true);
    auto& zombie = test.monster(0, "zombie1");
    zombie.can_walk = zombie.switch_ai = true;
    test.mon_level(1, 100, 0, 0, 0);
    auto& sub = test.data.missiles["sub"];
    sub.name = "sub";
    sub.range = 5;
    World world(&test.data, -1, -1);
    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);
    world.level = &open;
    auto& fight = world.fight;
    fight.enter(&open);
    fight.skill_level = [](int) { return 1; };
    fight.skill_base = fight.skill_level;
    world.actor->player.x = 8.1f; world.actor->player.y = 8.1f;       // subtile (40, 40)
    auto& values = world.actor->character.stats.values;
    values[d2d::d2s::kMaxLife] = values[d2d::d2s::kMaxMana] = 100 << 8;
    std::uint32_t now = 1000 * 40;
    int acted = 0;
    for (const int srv_do : { 10, 14, 15, 25, 26, 27, 28, 29, 33 }) {
        auto& info = test.data.missiles["do" + std::to_string(srv_do)];
        info.name = "do" + std::to_string(srv_do);
        info.srv_do = srv_do;
        info.sub = "sub";
        info.range = 30;
        info.param1 = 4;
        if (srv_do == 14) info.param2 = int(d2d::rules::ServerDoFunction::kCurse);
        if (srv_do == 27) { info.param2 = 5; info.etype = 0; info.emin = info.emax = 10; info.hitshift = 8; }
        if (srv_do == 28) { info.param2 = 5; info.param3 = 3; info.param4 = 25; }
        if (srv_do == 29 || srv_do == 33) { info.param1 = 9; skill.calc[0] = constant(50); }
        fight.missiles.clear(); fight.pending.clear(); fight.monsters.clear();
        Monster monster;
        monster.type = 0;
        monster.id = 100;
        monster.hit_points = monster.stats.hit_points = 100000;
        monster.unit.x = 8.3f; monster.unit.y = 8.1f;
        fight.monsters.push_back(std::move(monster));
        const std::uint32_t born = now;
        Missile made{ &info, 8.1f, 8.1f, 0, 0, 0, born, born + 30 * 40, {} };
        made.friendly = true; made.caster = world.actor->id; made.skill = 1; made.level = 1;
        made.seed = d2d::rules::Rng{ 1 };
        fight.missiles.push_back(std::move(made));
        for (int passed = 0; passed < 30; ++passed) {
            now = born + std::uint32_t(passed + 1) * 40;
            fight.pending.clear();
            fight.monsters[0].curse = {};
            const int life_before = fight.monsters[0].hit_points;
            values[d2d::d2s::kLife] = values[d2d::d2s::kMana] = 1 << 8;
            fight.missile_tick(now);
            const bool did = srv_do == 14 ? fight.monsters[0].curse.skill == 1
                           : srv_do == 27 ? fight.monsters[0].hit_points < life_before
                           : srv_do == 29 ? values[d2d::d2s::kLife] > (1 << 8)
                           : srv_do == 33 ? values[d2d::d2s::kMana] > (1 << 8)
                                          : !fight.pending.empty();
            const Act* want = nullptr;
            for (const auto& act : kActs)
                if (act.srv_do == srv_do && act.passed == passed) want = &act;
            if (did != (want != nullptr)) {
                std::printf("FAIL: do %d, %d frames passed: d2d %d, game.exe %d\n", srv_do, passed, int(did), int(want != nullptr));
                return 1;
            }
            if (!did) continue;
            ++acted;
            if (srv_do == 10 || srv_do == 25) {
                const auto& drop = fight.pending.front();
                assert(int(std::floor(drop.x * 5)) == want->to_x && int(std::floor(drop.y * 5)) == want->to_y);
            }
        }
        now += 40;
    }
    assert(acted == int(std::size(kActs)));
    // A drop asks its spot's mask first (FUN_0064cb30): do 10 mask 5, do 25 mask 0x45.
    const auto drops_on = [&](int srv_do, std::uint16_t wall) {
        std::ranges::fill(open.walk, wall);
        fight.missiles.clear(); fight.pending.clear();
        Missile made{ &test.data.missiles["do" + std::to_string(srv_do)], 8.1f, 8.1f, 0, 0, 0, now, now + 30 * 40, {} };
        made.friendly = true; made.caster = world.actor->id; made.skill = 1; made.level = 1;
        fight.missiles.push_back(std::move(made));
        now += 40;
        fight.missile_tick(now);                                      // 0 frames passed
        return !fight.pending.empty();
    };
    assert(drops_on(10, 0) && drops_on(25, 0));
    assert(!drops_on(10, 0x04) && !drops_on(25, 0x04));
    assert(drops_on(10, 0x40) && !drops_on(25, 0x40));
    std::printf("OK: %d frames acted on, as game.exe's\n", acted);
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
