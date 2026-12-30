// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A Cursed boss's hook on a missile's hit (0x5ad8c6 -> 0x57c83f -> FUN_005a2530) judges a monster foe by its
// owner's side as a melee hit's does (FUN_00554200, the walk at 0x554250), through Fight's own tick. No game data.

#include <ai/units.hpp>
#include <character.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <test_data.hpp>
#include <uniques.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::game;

namespace {
constexpr int kZombie = 1, kAmplify = 66, kBoss = 900, kOwner = 901, kMinion = 902, kStray = 903;

// Whether the boss's Amplify Damage is on it.
bool amplified(const Monster& monster) {
    return monster.curse.skill == kAmplify || std::ranges::contains(monster.states, kAmplify, &Monster::SkillState::skill);
}
}  // namespace

// The boss's shot lands on the player: a stray neutral unit beside them is cursed, another unique's is not.
int main() try {
    d2d::test::TestData test;
    test.skill(kAmplify, "Amplify Damage").aurarange.code = { { d2d::rules::Calc::Const, 20 } };
    test.monster(kZombie, "zombie1");
    Level open;
    open.ds1 = d2d::ds1::Map(32, 32, 1, 1);                // 160 x 160 subtiles, nothing blocked
    open.walk.assign(160 * 160, 0);
    Character character;
    character.character_class = d2d::d2s::kSorceress;
    character.name = "Sorceress";
    character.stats.values[d2d::d2s::kLevel] = 1;
    character.stats.values[d2d::d2s::kLife] = 1000 << 8;
    character.stats.values[d2d::d2s::kMaxLife] = 1000 << 8;
    World world(&test.data, -1, -1);
    world.enter(character);
    world.level = &open;
    auto& fight = world.fight;
    fight.enter(&open);
    auto& actor = *world.actor;
    actor.player.x = actor.player.y = 16.1f;

    fight.monsters.clear();
    fight.monsters.reserve(4);
    const auto add = [&](int id, int align, float x, float y) -> Monster& {
        auto& made = fight.monsters.emplace_back();
        made.type = kZombie;
        made.id = id;
        made.row_align = align == 1 ? 2 : 0;               // neutral (MonStats Align 2) or evil
        made.align = align;
        made.stats.hit_points = made.hit_points = 100000;
        made.mode = "NU";
        made.unit.x = x;
        made.unit.y = y;
        return made;
    };
    auto& boss = add(kBoss, 0, 19.1f, 16.1f);
    boss.boss = d2d::rules::Boss::unique;
    boss.mods = { d2d::rules::umod::curse };
    boss.stats.level = 10;
    add(kOwner, 0, 25.1f, 25.1f).boss = d2d::rules::Boss::unique;
    add(kMinion, 1, 16.5f, 16.1f).party_owner = kOwner;    // neutral, but the other unique's
    add(kStray, 1, 16.1f, 16.5f);                          // neutral, nobody's

    GameData::MissileInfo shot;
    shot.range = 25;
    std::uint32_t now = 1000 * kTickMs;
    bool cursed = false;
    for (int frame = 0; frame < 64 && !cursed; ++frame) {   // the hook takes 3 in 4 (a draw on the boss's seed)
        auto& missile = fight.missiles.emplace_back();
        missile.info = &shot;
        missile.x = actor.player.x;
        missile.y = actor.player.y;
        missile.born = now;
        missile.dies = now + 25 * kTickMs;
        missile.owner = kBoss;
        missile.src.level = 99;
        missile.src.a2_min = missile.src.a2_max = 1;
        missile.src.to_hit = missile.src.to_hit2 = 1'000'000;
        now += kTickMs;
        world.tick({}, now, now - kTickMs);
        cursed = amplified(fight.monsters[3]);
    }
    assert(cursed);                                        // the shot's hook ran
    assert(!amplified(fight.monsters[2]));                  // judged by its owner: no enemy of an evil boss
    std::puts("OK: a shot's Cursed hook judges a monster foe by its owner's side (FUN_00554200)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_cursed_shot: %s\n", error.what());
    return 1;
}
