// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// FUN_0057d9b0 rolls to-hit on whatever unit pointer it's given, dead or
// not: a merc's corpse still has its own seed (+0x20/+0x24) in game.exe
// past its DT's end, the same as a dropped pet's. Fight::merc_turn stamps
// that seed onto any in-flight missile the merc owns before dropping it
// (Fight::owner_seed, missiles.cpp), sharing one retained seed across the
// merc's missiles the way its one unit would, and leaves a co-op
// partner's own merc's missiles alone (Missile::caster, not just
// by_merc). No game data.
#include <ai/units.hpp>
#include <fight.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    d2d::test::TestData fixture;
    World world(&fixture.data, -1, -1);
    auto& hero = *world.actor;
    hero.merc.emplace();
    hero.merc->mode = "DT";
    hero.merc->mode_until = 1000;
    hero.merc->seed = d2d::rules::Rng{ 0xFACE };

    Fight::Hero partner;              // a co-op partner, whose own live merc's missile must stay untouched
    partner.id = hero.id + 1;
    world.fight.heroes.push_back(&partner);

    world.fight.missiles.reserve(3);   // so the later references below survive every emplace_back
    auto& missile = world.fight.missiles.emplace_back();
    missile.by_merc = true; missile.caster = hero.id;
    assert(!missile.owner_unit_seed);
    auto& other = world.fight.missiles.emplace_back();   // a second missile from the same merc: one unit, one seed, in game.exe
    other.by_merc = true; other.caster = hero.id;
    assert(!other.owner_unit_seed);
    auto& foreign = world.fight.missiles.emplace_back();   // the partner's own merc's missile: a different caster
    foreign.by_merc = true; foreign.caster = partner.id;
    assert(!foreign.owner_unit_seed);

    const Crowd crowd;
    world.fight.merc_turn(1000, 0.04f, crowd, false);
    world.fight.heroes.pop_back();

    assert(!hero.merc.has_value());                                        // the merc is gone, as game.exe's DT corpse isn't
    assert(missile.owner_unit_seed != nullptr);
    assert(missile.owner_unit_seed->low == 0xFACEu && missile.owner_unit_seed->high == 666u);
    assert(other.owner_unit_seed == missile.owner_unit_seed);              // shared, not a second copy at the same state
    assert(!foreign.owner_unit_seed);                                      // the partner's merc is untouched by this one dying
    missile.owner_unit_seed->next();
    assert(other.owner_unit_seed->low == missile.owner_unit_seed->low);    // rolling one advances the other too
    std::puts("OK: a dropped merc's seed is kept for its in-flight missile's to-hit roll, a co-op partner's left alone");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_merc_missile_seed_kept: %s\n", error.what());
    return 1;
}
