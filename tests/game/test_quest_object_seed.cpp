// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A quest's object (the last portals, the Ancients' farewell, Fana) is made as FUN_00555230 makes any
// object: its unit seed {a game seed step, 666} (FUN_00552df0), its init (FUN_0054f5d0) on the game's
// object seed (a PreOperate row's rand(14)); the fight's rng takes no part.
// Made-up objects.txt rows (test_data.hpp): the rule, not the game's numbers.

#include <character.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_builder.hpp>
#include <rules.hpp>
#include <test_data.hpp>
#include <txt.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <memory>
#include <span>
#include <string>
#include <utility>

using namespace d2d::game;

namespace {

d2d::txt::Table table(const std::string& text) {
    return d2d::txt::Table(std::as_bytes(std::span(text.data(), text.size())));
}

bool same(const d2d::rules::Rng& left, const d2d::rules::Rng& right) { return left.low == right.low && left.high == right.high; }

}  // namespace

int main() try {
    constexpr int kPlain = 561, kPreOperate = 565;
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    auto builder = std::make_shared<GameData::LevelBuilder>();
    builder->objects = table("Id\tToken\tInitFn\tPreOperate\n561\tfw\t0\t0\n565\tlp\t0\t1\n");
    builder->obj_row["561"] = 0;
    builder->obj_row["565"] = 1;
    data.builder = std::move(builder);
    Character character;
    character.name = "Pilgrim";
    World world(&data, -1, -1);
    world.enter(character);
    Level open;
    open.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    open.walk.assign(40 * 40, 0);
    world.level = &open;
    for (const int oid : { kPlain, kPreOperate }) {
        const auto before = open.npcs.size();
        const auto fight_rng = world.fight.rng, objects = world.fight.spawning.objects;
        auto expected = world.fight.spawning.game;
        const auto unit_seed = expected.next();
        world.make_quest_object(open, oid, 20, 20);
        assert(open.npcs.size() == before + 1);
        assert(open.npcs.back().seed.low == unit_seed && open.npcs.back().seed.high == 666);
        assert(same(world.fight.spawning.game, expected));
        assert(same(world.fight.spawning.objects, objects) == (oid == kPlain));   // only PreOperate draws on the object seed
        assert(same(world.fight.rng, fight_rng));
    }
    std::puts("OK: a quest's object takes a game seed step as its unit seed, its init the object seed's (FUN_00555230)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_object_seed: %s\n", error.what());
    return 1;
}
