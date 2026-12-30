// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Cairn Stones' lightning: missile 288's do 17 (FUN_005af240) drops SubMissile1 while its frames left are
// under Range - Param1 and over Param1, every Param2 frames passed (FUN_005a9820), each at rand(2r) - r on
// each axis (r = Param3 - 1) on its seed set to {its subtile x + the frames passed, 666}. Each is a server
// missile of the operator's (a game seed step) that strikes a monster, and takes nothing off one on their side
// (FUN_0057c6c0); it is spent on the owner's side (FUN_005a8730 with CollideFriend). The drop frames and spots are game.exe's (tools/emu/cairn_sky.py inc).
// Zero-MPQ regression test using d2d::test::TestData (made-up rows, so it runs in CI).

#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <memory>
#include <utility>
#include <vector>

using namespace d2d::game;

// Do 17's drops frame by frame (FUN_005af240), then a sky missile on an enemy and on a converted one (FUN_0057c6c0).
int main() try {
    d2d::test::TestData test;
    test.skill(0, "Attack");
    test.monster(0, "zombie1");
    test.mon_level(1, 100, 0, 0, 0);
    auto& stones = test.data.missiles["cairnstones"];
    stones.name = "cairnstones";
    stones.srv_do = 17;
    stones.sub = "cairnstonessky";
    stones.range = 300; stones.param1 = 40; stones.param2 = 2; stones.param3 = 17;
    auto& sky = test.data.missiles["cairnstonessky"];
    sky.name = "cairnstonessky";
    sky.srv_do = 1; sky.range = 5; sky.size = 2; sky.collide_friend = sky.collide_kill = true;
    sky.etype = 1; sky.emin = sky.emax = 6; sky.hitshift = 8;
    World world(&test.data, -1, -1);
    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);
    world.level = &open;
    auto& fight = world.fight;
    fight.enter(&open);
    fight.skill_level = [](int) { return 1; };
    fight.skill_base = fight.skill_level;
    constexpr std::uint32_t kBorn = 1000 * 40;                       // the flash at subtile (40, 40): tile 8.1
    Missile flash{ &stones, 8.1f, 8.1f, 0, 0, 0, kBorn, kBorn + 300 * 40, {} };
    flash.visual_only = true; flash.friendly = true; flash.caster = world.actor->id; flash.skill = 0; flash.level = 1;
    flash.seed = d2d::rules::Rng{ 1 };
    fight.missiles.push_back(std::move(flash));
    struct Drop { int passed, to_x, to_y; };
    static constexpr Drop kDrops[] = {
#include <cairn_sky_cases.inc>
    };
    std::size_t drops = 0;
    Missile bolt{};
    for (int passed = 0; passed < 300; ++passed) {
        const bool due = drops < std::size(kDrops) && kDrops[drops].passed == passed;
        d2d::rules::Rng game = fight.spawning.game;
        fight.pending.clear();
        fight.missile_tick(kBorn + std::uint32_t(passed + 1) * 40);   // d2d's first run is at age 1
        assert(fight.pending.size() == (due ? 1u : 0u));
        if (!due) continue;
        const auto& made = fight.pending.front();
        assert(made.info == &sky && made.friendly && made.caster == world.actor->id && made.skill == 0 && !made.visual_only);
        assert(int(std::floor(made.x * 5)) == kDrops[drops].to_x && int(std::floor(made.y * 5)) == kDrops[drops].to_y);
        game.next();
        assert(fight.spawning.game.low == game.low && fight.spawning.game.high == game.high);   // one step a missile
        bolt = made;
        ++drops;
    }
    assert(drops == std::size(kDrops));

    Monster monster;
    monster.type = 0;
    monster.id = 100;
    monster.hit_points = monster.stats.hit_points = 1000;
    fight.monsters.push_back(std::move(monster));
    fight.strike(bolt, 0, kBorn + 301 * 40, {}, nullptr, true);
    assert(fight.monsters[0].hit_points == 994);
    fight.monsters[0].align = 2;                                     // a converted one: its own side
    fight.strike(bolt, 0, kBorn + 302 * 40, {}, nullptr, true);
    assert(fight.monsters[0].hit_points == 994);
    // On the owner's side it is spent and takes nothing: the caster, then its merc, then a pet, each standing on it;
    // with nothing under it, it flies on.
    fight.monsters.clear();
    auto& hero = *world.actor;
    hero.character.stats.values[d2d::d2s::kLife] = hero.character.stats.values[d2d::d2s::kMaxLife] = 100 << 8;
    Monster friendly;
    friendly.type = 0;
    friendly.align = 2;
    friendly.hit_points = friendly.stats.hit_points = 1000;
    friendly.unit.x = bolt.x; friendly.unit.y = bolt.y;
    const auto spent = [&] {
        Missile sent = bolt;
        sent.born = 302 * 40; sent.dies = sent.born + 40000;
        sent.struck = std::make_shared<std::vector<int>>();
        fight.missiles.clear();
        fight.missiles.push_back(std::move(sent));
        fight.world(true, 303 * 40, 0.04f, Crowd{});
        return fight.missiles.empty();
    };
    hero.player.x = hero.player.y = 1.f;
    bool gone = spent();
    assert(!gone);
    hero.player.x = bolt.x; hero.player.y = bolt.y;
    gone = spent();
    assert(gone && hero.character.stats.values[d2d::d2s::kLife] == 100 << 8);
    hero.player.x = hero.player.y = 1.f;
    hero.merc = friendly;
    hero.merc->id = 101;
    gone = spent();
    assert(gone && hero.merc->hit_points == 1000);
    hero.merc.reset();
    auto& pet = hero.pets.emplace_back();
    pet.monster = friendly;
    pet.monster.id = 102;
    pet.where = &open;
    gone = spent();
    assert(gone && !hero.pets.empty() && hero.pets.front().monster.hit_points == 1000);
    pet.untargetable = true;                        // an unkillable pet (FUN_005a8730's unit flags): flown past
    gone = spent();
    assert(!gone);
    std::printf("OK: %zu drops; 6 lightning on an enemy, none on one of its side\n", drops);
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
