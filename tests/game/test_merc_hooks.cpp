// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The order a mercenary's item event hooks are filed in: its load ends with the requirements pass, the merc having
// unit flag 0x200 (FUN_00573270, FUN_0056ac10 -> FUN_0055df00 -> FUN_0055dbc0). docs/research/re/hireling.md
// "Its items' event hooks". No game data needed.
#include <character.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <hire.hpp>
#include <item_events.hpp>
#include <level.hpp>
#include <protocol.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <initializer_list>
#include <utility>
#include <vector>

namespace {

using namespace d2d::game;
using d2d::d2s::Item;
namespace body = d2d::d2s::body_location;

constexpr int kFreeze = d2d::rules::kStatFreeze, kHowl = d2d::rules::kStatHowl, kStupid = d2d::rules::kStatStupidity;

// A merc's item in body slot `slot` with event stat `stat`, last put on at `stamp` (0: a save's).
Item worn(int id, int slot, std::uint32_t stamp, int stat) {
    Item item{ .code = slot == body::kHead ? "cap" : "qui" };
    item.id = id;
    item.identified = true;
    item.location = d2d::d2s::item_location::kEquipped;
    item.slot = slot;
    item.set_stamp = stamp;
    item.props = { { stat, 0, 2 } };
    return item;
}

// `world`'s player with a living merc wearing `items`, its hooks filed.
void outfit(World& world, Level& field, std::initializer_list<Item> items) {
    world.level = &field;
    world.fight.enter(&field);
    auto& hero = *world.actor;
    hero.character.expansion = true;
    hero.merc.emplace();
    hero.merc->hit_points = 1;
    hero.character.merc_items = items;
    world.fight.gear_worn(0);
}

// The stats of the merc's hooks in the order its event walk runs them.
std::vector<int> walk(World& world) {
    const std::array stats{ kHowl, kStupid, kFreeze };
    std::vector<int> out;
    for (const auto& hook : world.fight.worn_hooks(true, stats)) out.push_back(hook.stat);
    return out;
}

// A field for the worlds to stand in.
Level make_field() {
    Level field;
    field.id = 2;
    field.ds1 = d2d::ds1::Map(20, 20, 0, 1);
    field.walk.resize(100 * 100);
    return field;
}

}   // namespace

// Each of the merc's filing moves: the join's pass (FUN_0055dbc0), a give (FUN_0054ced0), a take-off's and a revive's
// relink (FUN_0055f500, FUN_00577470).
int main() try {
    GameData game_data;
    game_data.rules.sets.resize(1);
    Level field = make_field();
    {   // A loaded set piece is put on again by the pass, so its hooks end up filed after the item read after it.
        World world(&game_data, -1, -1);
        world.level = &field;
        world.fight.enter(&field);
        Character entering;
        entering.expansion = true;
        auto helm = worn(1, body::kHead, 0, kFreeze);
        helm.quality = 5;
        helm.set_id = 0;
        entering.merc_items.push_back(std::move(helm));
        entering.merc_items.push_back(worn(2, body::kTorso, 0, kHowl));
        world.take_character(entering);
        assert((walk(world) == std::vector<int>{ kFreeze, kHowl }));
    }
    game_data.rules.item_info["qui"].type = "tors";
    auto& row = game_data.rules.hirelings.emplace_back();
    row.version = 0;                                        // a classic header's
    row.cls = 338;
    row.exp_per_level = 1;                                  // a level-0 merc: a revive costs nothing
    {   // A new item is filed after what the merc wears, the old one's keys gone first; a set piece then again after it.
        World world(&game_data, -1, -1);
        auto helm = worn(1, body::kHead, 2, kFreeze);
        outfit(world, field, { worn(2, body::kTorso, 1, kHowl), helm });
        assert((walk(world) == std::vector<int>{ kFreeze, kHowl }));
        world.actor->held = worn(3, 0, 0, kHowl);           // the same key as the one it replaces
        world.actor->held->location = d2d::d2s::item_location::kStored;
        world.apply(cmd::MercItem{ 0 }, 1000);
        assert(world.actor->held && world.actor->held->id == 2);
        assert((walk(world) == std::vector<int>{ kHowl, kFreeze }));
    }
    {   // The pass after it puts the worn set piece on again: its key is the newest.
        World world(&game_data, -1, -1);
        auto helm = worn(1, body::kHead, 1, kFreeze);
        helm.quality = 5;
        helm.set_id = 0;
        outfit(world, field, { helm });
        world.actor->held = worn(3, 0, 0, kHowl);
        world.actor->held->location = d2d::d2s::item_location::kStored;
        world.apply(cmd::MercItem{ 0 }, 1000);
        assert((walk(world) == std::vector<int>{ kFreeze, kHowl }));
    }
    {   // Taking one off relinks the rest in the order they joined, whatever went on last.
        World world(&game_data, -1, -1);
        outfit(world, field, { worn(1, body::kHead, 2, kHowl), worn(2, body::kTorso, 1, kFreeze), worn(3, body::kRightArm, 3, kStupid) });
        assert((walk(world) == std::vector<int>{ kStupid, kHowl, kFreeze }));
        world.apply(cmd::MercItem{ body::kRightArm }, 1000);
        assert((walk(world) == std::vector<int>{ kFreeze, kHowl }));
    }
    {   // An item's gems are in its list, so the relink files its keys as one, smallest first.
        World world(&game_data, -1, -1);
        auto helm = worn(1, body::kHead, 0, kFreeze);
        helm.socketed_items.emplace_back().props = { { kHowl, 0, 2 } };
        outfit(world, field, { helm, worn(3, body::kRightArm, 0, kStupid) });
        assert((walk(world) == std::vector<int>{ kStupid, kHowl, kFreeze }));
        world.apply(cmd::MercItem{ body::kRightArm }, 1000);
        assert((walk(world) == std::vector<int>{ kFreeze, kHowl }));
    }
    {   // A revive relinks what the dead merc wears.
        World world(&game_data, -1, -1);
        Level town = make_field();
        town.npcs.emplace_back().hc_idx = d2d::rules::kMercNpcs.front();
        outfit(world, town, { worn(1, body::kHead, 2, kHowl), worn(2, body::kTorso, 1, kFreeze) });
        assert((walk(world) == std::vector<int>{ kHowl, kFreeze }));
        world.actor->character.stats.values[d2d::d2s::kLife] = 256;
        world.actor->character.header.merc_seed = 1;
        world.actor->character.header.merc_dead = true;
        world.apply(cmd::ResurrectMerc{ 0 }, 1000);
        assert(!world.actor->character.header.merc_dead);
        assert((walk(world) == std::vector<int>{ kFreeze, kHowl }));
    }
    std::puts("OK: merc hook filing order");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_merc_hooks: %s\n", error.what());
    return 1;
}
