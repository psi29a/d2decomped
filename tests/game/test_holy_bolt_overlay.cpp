// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Holy Bolt's hit (FUN_005a9fb0) puts the missile row's ProgOverlay (+0x36,
// over 0) on the pet it heals as a one-shot (FUN_00621e40), whatever the
// amount: here calc1 and calc2 are 0, so the life stays and the overlay
// still comes. Made-up data (test_data.hpp); test_holy_bolt has the real rows.
// A heal makes no puff (the client's FUN_004cf3c0); an undead struck does, and one the Fist's bolt strikes, whose row has no
// ClientCol, doesn't.

#include <ai/units.hpp>
#include <client/missiles.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <overlays.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <memory>
#include <utility>
#include <vector>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    test.skill(101, "Holy Bolt").target_pet = true;
    test.monster(0, "pet");
    test.monster(1, "zombie").undead = true;
    test.monster(2, "fallen");
    auto& bolt = test.data.missiles["holybolt"];
    bolt.hit_func = 7;
    bolt.hit_par1 = 1;
    bolt.hit_par2 = 1;
    bolt.vel = 20;
    bolt.client_col = bolt.collide_kill = true;
    bolt.clt_hit = 9;
    bolt.clt_hit_pars = { 1, 1, 0 };
    auto& puff = test.data.missiles["teethexplode"];
    puff.range = 13;
    test.data.missiles["holybolt"].clt_rows = { &puff };
    test.data.missiles["holybolt"].clt_hit_subs[0] = &test.data.missiles["another"];   // the column only says whether, not which
    bolt.prog_overlay = "healing";
    test.data.overlay_rows = { nullptr, &test.data.overlays["healing"] };   // healing is Overlay.txt row 1

    World world(&test.data, -1, -1);
    auto& fight = world.fight;
    Monster pet_monster;
    pet_monster.type = 0;
    pet_monster.id = 42;
    pet_monster.stats.hit_points = 50;
    pet_monster.hit_points = 40;                                             // below full, so any heal would show
    Fight::Pet pet;
    pet.monster = pet_monster;
    world.actor->pets.push_back(std::move(pet));
    fight.monsters.push_back(std::move(pet_monster));

    Missile missile;
    missile.info = &bolt;
    missile.skill = 101;
    missile.level = 1;
    missile.friendly = true;
    missile.seed = d2d::rules::Rng{ 9 };
    const int life = fight.monsters.back().life_fine();
    assert(fight.skill_missile_hits(missile, 0, 1000));                       // it ends there, striking nothing
    assert(fight.monsters.back().life_fine() == life);                         // a heal of 0
    assert((fight.monsters.back().one_shots == d2d::rules::OneShots{ { 1, 1000 } }));
    assert((world.actor->pets.back().monster.one_shots == d2d::rules::OneShots{ { 1, 1000 } }));   // the pet's own copy too
    Level level;
    level.ds1 = d2d::ds1::Map(40, 40, 1, 1);
    level.walk.assign(200 * 200, 0);
    const auto puffs = [&](Missile& struck) {
        std::vector<Missile> laid;
        std::vector<int> undrawn;
        client_missile_hit({ level, 1000, laid, undrawn }, struck, true);
        return laid.size() == 1 && laid.front().info == &puff && laid.front().visual_only;
    };
    const bool pet_puffs = puffs(missile);
    assert(!pet_puffs);
    for (const int type : { 1, 2 }) {
        Monster foe;
        foe.type = type;
        foe.id = 50 + type;
        foe.stats.hit_points = foe.hit_points = 500;
        fight.monsters.push_back(std::move(foe));
        Missile struck = missile;
        struck.struck = std::make_shared<std::vector<int>>();
        fight.skill_missile_hits(struck, fight.monsters.size() - 1, 1000);
        const bool struck_puffs = puffs(struck);
        assert(struck_puffs == (type == 1));
        bolt.client_col = false;
        Missile fist = missile;
        fist.struck = std::make_shared<std::vector<int>>();
        fight.skill_missile_hits(fist, fight.monsters.size() - 1, 1000);
        const bool fist_puffs = puffs(fist);
        assert(!fist_puffs);
        bolt.client_col = true;
    }
    std::printf("holy bolt overlay: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_holy_bolt_overlay: %s\n", error.what());
    return 1;
}
