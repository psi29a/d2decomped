// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A shrine's own draws are on the seeds of the units its operate context holds (FUN_00583c70's ctx {game,
// object, player}): the gem shrine's rand(6) on the player's (FUN_00582c40: ctx +8, with no gem to raise),
// the exploding and poison shrines' count on the shrine's (FUN_005830e0 / FUN_00583410: ctx +4), and the
// warping shrine's boss on the monster's (FUN_005a4940); none on the fight's rng.
// The gem shrine takes the gem it raises and drops the better one on the ground (FUN_00582ac0).
// Made-up rows (test_data.hpp): the rule, not the game's numbers.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <rules.hpp>
#include <shrines.hpp>
#include <test_data.hpp>
#include <uniques.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

namespace {

bool same(const d2d::rules::Rng& left, const d2d::rules::Rng& right) { return left.low == right.low && left.high == right.high; }

}  // namespace

int main() try {
    constexpr int kZombieRow = 2;
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    auto& zombie_type = fixture.monster(kZombieRow, "zombie1");
    zombie_type.can_walk = true;
    zombie_type.height = 1;
    fixture.mon_level(1, 100, 10, 10, 10);
    data.shrines = { d2d::rules::ShrineRow{ .code = 18 }, d2d::rules::ShrineRow{ .code = 21, .arg0 = 1, .arg1 = 4 },
                     d2d::rules::ShrineRow{ .code = 22, .arg0 = 1, .arg1 = 4 }, d2d::rules::ShrineRow{ .code = 20 } };
    Character character;
    character.name = "Pilgrim";
    World world(&data, -1, -1);
    world.enter(character);
    Level open;
    open.id = 2;
    open.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    open.walk.assign(40 * 40, 0);
    open.rooms.resize(1);
    open.rooms[0].width = 8; open.rooms[0].height = 8;
    open.room_flags.assign(1, 0);
    world.level = &open;
    world.fight.enter(&open);
    world.fight.monsters.clear();
    world.actor->player.x = world.actor->player.y = 4.1f;
    auto& shrine = open.npcs.emplace_back();
    shrine.root = "objects";
    shrine.operate_fn = d2d::rules::operate_fn::kShrine;
    shrine.x = 4.5f; shrine.y = 4.1f;
    shrine.seed = d2d::rules::Rng{ 0x77 };
    constexpr int kShrine = 0;

    std::uint32_t now = 1000;
    auto fight_rng = world.fight.rng, player_seed = world.actor->seed, shrine_seed = open.npcs[kShrine].seed;
    world.operate(kShrine, now, 0);                                  // gem
    assert(!same(world.actor->seed, player_seed) && same(open.npcs[kShrine].seed, shrine_seed) && same(world.fight.rng, fight_rng));
    // A gem in the inventory: it goes, and the better one lies on the ground.
    data.rules.item_base["gcv"].better_gem = "gfv";
    data.rules.item_info["gfv"].flippy = "flpgsd";                // only what has one lands
    auto& gem = world.actor->character.items.emplace_back();
    gem.code = "gcv"; gem.location = d2d::d2s::item_location::kStored; gem.panel = d2d::d2s::item_panel::kInventory;
    const auto lying = world.loot.ground.size();
    player_seed = world.actor->seed;
    now += 40000;
    world.operate(kShrine, now, 0);
    assert(world.actor->character.items.empty() && same(world.actor->seed, player_seed));
    assert(world.loot.ground.size() == lying + 1 && world.loot.ground.back().item.code == "gfv");
    for (const int row : { 1, 2 }) {                                 // exploding, poison
        now += 40000;
        fight_rng = world.fight.rng; player_seed = world.actor->seed; shrine_seed = open.npcs[kShrine].seed;
        world.operate(kShrine, now, row);
        assert(!same(open.npcs[kShrine].seed, shrine_seed) && same(world.actor->seed, player_seed) && same(world.fight.rng, fight_rng));
    }

    // Warping (FUN_00583050 -> FUN_005a4940): the nearest plain monster turns boss on its own seed.
    auto zombie = make_monster(data, kZombieRow, 5.1f, 4.1f, world.fight.rng, 0, true, 1, open.id, d2d::rules::Rng{ 0x99 });
    zombie.mode = "NU";
    const auto zombie_seed = zombie.seed;
    world.fight.add_monster(std::move(zombie));
    fight_rng = world.fight.rng;
    now += 40000;
    world.operate(kShrine, now, 3);
    const auto& warped = world.fight.monsters.back();
    assert(warped.boss != d2d::rules::Boss::none && !same(warped.seed, zombie_seed) && same(world.fight.rng, fight_rng));
    std::puts("OK: the gem shrine rolls on the player's seed, the exploding and poison shrines' counts on the shrine's, warping on the monster's");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_shrine_seeds: %s\n", error.what());
    return 1;
}
