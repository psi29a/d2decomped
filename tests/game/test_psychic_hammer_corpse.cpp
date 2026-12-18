// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Psychic Hammer (FUN_005d3140) at a monster that died before the action frame: FUN_005d30f0 doesn't ask
// whether it's alive, so the record's roll and the knockback's draw both come off the caster's seed as at a
// live one; the damage (FUN_0057c6c0) stops at its dead test (FUN_005541b0), so the corpse is left as it was.
// No game data: made-up rows (test_data.hpp).

#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

namespace {

constexpr int kHammer = 290, kZombie = 1;

// The actor's seed after one hammer at a zombie of `life`, and the zombie's life after.
std::pair<std::uint32_t, int> hammer_at(d2d::test::TestData& test, int life) {
    World world(&test.data, -1, -1);
    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);
    world.level = &open;
    auto& fight = world.fight;
    fight.enter(&open);
    auto& actor = *world.actor;
    actor.seed = d2d::rules::Rng(1234);
    auto& zombie = fight.monsters.emplace_back();
    zombie.type = kZombie; zombie.id = 7; zombie.stats.hit_points = 100; zombie.hit_points = life;
    zombie.mode = life > 0 ? "NU" : "DD";
    zombie.unit.x = 10.f; zombie.unit.y = 10.f;
    actor.player.x = 9.f; actor.player.y = 10.f;
    actor.attack_mon = 0;
    fight.skill_level = [](int id) { return id == kHammer ? 1 : 0; };
    const auto* hammer = test.data.skills.get(kHammer);
    fight.spot(*hammer, 400000, fight.player_caster(kHammer));
    return { actor.seed.next(), fight.monsters[0].hit_points };
}

}  // namespace

int main() try {
    d2d::test::TestData test;
    auto& hammer = test.skill(kHammer, "Psychic Hammer");
    hammer.srvdofunc = d2d::rules::ServerDoFunction::kPsychicHammer;
    hammer.calc[0].code = { { d2d::rules::Calc::Const, 50 } };
    test.monster(kZombie, "zombie1");
    const auto [live_seed, live_life] = hammer_at(test, 100);
    const auto [corpse_seed, corpse_life] = hammer_at(test, 0);
    assert(live_seed == corpse_seed);
    assert(corpse_life == 0);
    std::printf("OK: a hammer at a corpse rolls as at a live one (seed %u) and leaves it be\n", corpse_seed);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_psychic_hammer_corpse: %s\n", error.what());
    return 1;
}
