// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Hit 43 (FUN_005ac350, the overseers' healing vortex): the unit it strikes gains its skill's
// min + a draw under max - min on the missile's seed, up to its max life, the overlay when it
// wasn't full, and takes no blow; the return is CollideKill. tools/emu/missmode.py 5ac350 holds
// game.exe's to the same model. No game data: rows typed in.

#include <ai.hpp>
#include <ai/units.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <missile_flight.hpp>
#include <missile_hits.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <optional>
#include <span>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

// missmode.py 5ac350's (life, max, min, max damage) cases: the draw first, the cap, the overlay.
void heal_rules() {
    struct Case {
        int life, max_life, low, high;
    };
    for (const auto& one : { Case{ 10, 100, 20, 50 }, Case{ 100, 100, 20, 50 }, Case{ 90, 100, 20, 50 }, Case{ 0, 100, 5, 5 }, Case{ 120, 100, 1, 3 } }) {
        d2d::rules::Rng seed(0x1234), drawn(0x1234);
        const auto healed = d2d::rules::vortex_heal(one.life, one.max_life, one.low, one.high, seed);
        const int want = std::min(one.life + drawn(one.high - one.low) + one.low, one.max_life);
        assert(healed.life == want);
        assert(healed.overlay == (one.life != one.max_life));
        assert(seed.low == drawn.low);                  // at its max the seed still steps; a span of 0 doesn't
    }
    d2d::rules::Rng full(9);
    const auto unchanged = d2d::rules::vortex_heal(100, 100, 20, 50, full);
    assert(unchanged.life == 100 && !unchanged.overlay && full.low != 9);
    d2d::rules::Rng flat(9);
    const auto fixed = d2d::rules::vortex_heal(0, 100, 5, 5, flat);
    assert(fixed.life == 5 && fixed.overlay && flat.low == 9);
}

Level open_level() {
    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);          // 80 x 80 subtiles, nothing blocked
    open.walk.assign(80 * 80, 0);
    return open;
}

struct Healed {
    int calls = 0, low = 0, high = 0;
    std::uint32_t seed_low = 0;
};

// A vortex on a foe at its spot: the heal callback's calls, and whether the missile is still there.
bool strike(const GameData::MissileInfo& info, std::optional<std::pair<int, int>> heal, Foe& foe, Healed& healed) {
    const Level open = open_level();
    Missile vortex;
    vortex.owner = 7; vortex.owner_align = 0;
    vortex.info = &info;
    vortex.x = vortex.y = 10.1f;
    vortex.born = 0; vortex.dies = 100000;
    vortex.heal = heal;
    vortex.seed = d2d::rules::Rng(0x55);
    std::vector<Missile> missiles{ std::move(vortex) };
    d2d::rules::Rng game_seed(3);
    missiles_update(open, missiles, std::span<Foe>(&foe, 1), game_seed, 400, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                    [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {}, NoOwnerSeed{}, NoLeech{},
                    [&](const Foe& struck, const Missile& missile, d2d::rules::Rng& seed) {
                        assert(&struck == &foe && missile.heal);
                        ++healed.calls;
                        healed.low = missile.heal->first; healed.high = missile.heal->second;
                        healed.seed_low = seed.low;
                    });
    return !missiles.empty();
}

// In the flight: the heal on the foe with the missile's own seed, no blow; CollideKill 1 ends it,
// 0 passes the foe by; with no skill (no heal) nothing is healed and it ends.
void flight() {
    GameData::MissileInfo info;
    info.hit_func = 43; info.collide_friend = true; info.collide_kill = true;
    const auto make_foe = [] {
        Foe foe;
        foe.x = foe.y = 10.1f;
        foe.fighter = d2d::rules::simple_fighter(5, 9, 100, 0);
        return foe;
    };
    Foe friendly = make_foe();
    Healed healed;
    const bool left = strike(info, std::pair{ 10 << 8, 20 << 8 }, friendly, healed);
    assert(!left && healed.calls == 1 && healed.low == 10 << 8 && healed.high == 20 << 8);
    assert(healed.seed_low == 0x55);                  // the missile's seed, handed over before the draw
    assert(friendly.damage == 0 && friendly.hits == 0 && friendly.blows.empty());

    info.collide_kill = false;
    Foe passed = make_foe();
    Healed again;
    const bool flies_on = strike(info, std::pair{ 10 << 8, 20 << 8 }, passed, again);
    assert(flies_on && again.calls == 1 && passed.blows.empty());

    info.collide_kill = false;
    Foe skill_less = make_foe();
    Healed none;
    const bool kept = strike(info, std::nullopt, skill_less, none);
    assert(!kept && none.calls == 0 && skill_less.blows.empty());
}

// As the overseer casts it (andariel_missile): the heal range is Healing Vortex's physical at the
// level (Skills.txt row 291: MinDam 10, MaxDam 20, 5 a level each, HitShift 8); a row with no
// skill carried has none.
void made() {
    GameData game_data;
    auto& row = game_data.missiles["healing vortex"];
    row.name = "healing vortex"; row.hit_func = 43; row.range = 100; row.skill = "Healing Vortex";
    d2d::rules::Skill vortex;
    vortex.id = 291; vortex.mindam = 10; vortex.maxdam = 20; vortex.hitshift = 8;
    vortex.mindam_lev = { 5, 5, 5, 5, 5 }; vortex.maxdam_lev = { 5, 5, 5, 5, 5 };
    const Monster overseer;
    std::vector<Missile> missiles;
    andariel_missile(game_data, overseer, "healing vortex", 1, 0, 0, missiles, 3, &vortex);
    assert(missiles.size() == 1 && missiles[0].heal == std::pair((10 + 2 * 5) << 8, (20 + 2 * 5) << 8));
    andariel_missile(game_data, overseer, "healing vortex", 1, 0, 0, missiles, 3, nullptr);
    assert(missiles.size() == 2 && !missiles[1].heal);
}

// Fight::vortex_heals on the unit behind each foe, made-up data (test_data.hpp): a merc's cap is its own max life
// (merc_max_life, not its stats' 1), a live monster's its max; a unit an earlier missile killed this frame (the
// foes are as the frame began) takes the draw and no life, a dead player too.
void fight_heals() {
    using namespace d2d::d2s;
    d2d::test::TestData test;
    World world(&test.data, -1, -1);
    Level area;
    area.id = d2d::rules::level_ids::kBloodMoor;
    area.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    area.walk.assign(80 * 80, 0);
    world.level = &area;
    auto& fight = world.fight;
    fight.enter(&area);
    auto& hero = *world.actor;
    GameData::MissileInfo info;
    info.hit_func = 43;
    Missile vortex;
    vortex.info = &info;
    const auto heal_with = [&](int id, int low, int high) {
        vortex.heal = std::pair{ low, high };
        Foe foe;
        foe.id = id;
        d2d::rules::Rng seed(0x77);
        fight.vortex_heals(foe, vortex, seed, 80000);
        return seed;
    };
    auto& merc = hero.merc.emplace();
    merc.id = 900; merc.mode = "NU"; merc.hit_points = 10; merc.stats.hit_points = 1;
    hero.merc_st.life = 100;
    static_cast<void>(heal_with(-3 - 2 * hero.id, 50 << 8, 50 << 8));
    assert(hero.merc->life_fine() == 60 << 8);                          // capped at 100, not at its stats' 1
    static_cast<void>(heal_with(-3 - 2 * hero.id, 70 << 8, 70 << 8));
    assert(hero.merc->life_fine() == 100 << 8);
    hero.merc.reset();

    auto& live = fight.monsters.emplace_back();
    live.id = 500; live.hit_points = 10; live.stats.hit_points = 100; live.mode = "NU";
    static_cast<void>(heal_with(500, 5 << 8, 5 << 8));
    assert(fight.monsters[0].life_fine() == 15 << 8);
    fight.monsters[0].hit_points = 0; fight.monsters[0].mode = "DT";   // killed earlier this frame
    const auto stepped = heal_with(500, 10 << 8, 20 << 8);
    assert(fight.monsters[0].life_fine() == 0 && !fight.monsters[0].alive() && stepped.low != 0x77);

    auto& values = hero.character.stats.values;
    values[kMaxLife] = 100 << 8; values[kLife] = 40 << 8;
    static_cast<void>(heal_with(-2 - 2 * hero.id, 30 << 8, 30 << 8));
    assert(values[kLife] == 70 << 8);
    values[kLife] = 0;
    static_cast<void>(heal_with(-2 - 2 * hero.id, 30 << 8, 30 << 8));
    assert(values[kLife] == 0);
}

}  // namespace

int main() try {
    heal_rules();
    flight();
    made();
    fight_heals();
    std::puts("OK: hit 43 heals what game.exe's does and deals nothing");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_healing_vortex: %s\n", error.what());
    return 1;
}
