// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Radament's GreaterMummy think (FUN_005f2b10 at 0x5f2c47 -> FUN_00599420):
// past the A1/A2 melee branches, thinking in Sewers Level 3 (0x31) advances
// a2q1 to state 3 / log 2, marks every eligible player's bit 4, clears
// pending, and sends ev::QuestNews{9, 2} once without triggering Izual's
// act4_update or advancing outside Sewers Level 3 / in hosted games.

#include <act2/radament.hpp>
#include <act4/izual.hpp>
#include <ai.hpp>
#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <montypes.hpp>
#include <quest.hpp>
#include <rules.hpp>
#include <world.hpp>
#include <world/events.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>
#include <variant>
#include <vector>

using namespace d2d::game;

namespace {

Monster make_radament(float pos_x, float pos_y) {
    Monster monster;
    monster.id = 1;
    monster.type = d2d::rules::monster_ids::kRadament;
    monster.hit_points = 100;
    monster.stats.hit_points = 100;
    monster.unit.x = pos_x;
    monster.unit.y = pos_y;
    monster.mode = "NU";
    monster.next_act = 0;
    return monster;
}

}   // namespace

int main() try {
    GameData data;
    data.mon_bin.resize(0x100, std::size_t{ 999 });
    data.monsters.types.resize(std::size_t(d2d::rules::monster_ids::kRadament) + 1);
    auto& rad_type = data.monsters.types[d2d::rules::monster_ids::kRadament];
    rad_type.ai_name = "GreaterMummy";
    rad_type.can_walk = true;
    rad_type.diff[0].aip = { 100, 0, 0, 0, 10, 0, 0, 0 };   // aip1 = 100 % -> A1 in melee, A2 within 5
    rad_type.diff[0].aidist = 40;

    Level sewers;
    sewers.id = d2d::rules::level_ids::kSewersLevel3;
    sewers.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    sewers.walk.assign(std::size_t(16 * 5 * 16 * 5), 0);

    Level sewers2;
    sewers2.id = d2d::rules::level_ids::kSewersLevel2;
    sewers2.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    sewers2.walk.assign(std::size_t(16 * 5 * 16 * 5), 0);

    World world(&data, -1, -1);
    world.level = &sewers;
    world.fight.enter(&sewers);
    auto& lead = world.lead();
    auto& partner = world.add_player();
    lead.character.stats.values[d2d::d2s::kLife] = std::int64_t(100) << 8;
    lead.character.stats.values[d2d::d2s::kMaxLife] = std::int64_t(100) << 8;
    lead.player.x = 5.0f;
    lead.player.y = 5.0f;
    partner.player.x = 5.2f;
    partner.player.y = 5.0f;

    auto run_think = [&](Level& where, float rad_x, float rad_y, std::uint32_t now_ms) {
        world.fight.monsters.clear();
        auto rad = make_radament(rad_x, rad_y);
        rad.aware = true;
        world.fight.monsters.push_back(std::move(rad));
        std::array<Foe, 1> foes{ world.fight.player_foe(now_ms) };
        Crowd crowd;
        std::vector<Missile> missiles;
        d2d::rules::Rng game_seed{ 7 };
        monster_update(data, where, world.fight.monsters[0], foes, game_seed, now_ms, 0.04f, crowd, missiles, world.fight.monsters);
    };

    // 1. Melee range (aip1 = 100 % -> A1/A2 early return before 0x5f2c47): does not set greeted or advance a2q1.
    run_think(sewers, 5.2f, 5.0f, 1000);
    assert(!world.fight.monsters[0].greeted);
    world.act2_update();
    assert(world.radament.state == 1 && world.radament.log == 0 && lead.events.empty());

    // 2. Outside range 5 (skips A1/A2 -> reaches 0x5f2c47) on a non-Sewers-3 level: greeted cleared, quest untouched,
    //    and act4_update (Izual) is not triggered.
    world.level = &sewers2;
    run_think(sewers2, 9.0f, 5.0f, 2000);
    assert(world.fight.monsters[0].greeted);
    world.act2_update();
    world.act4_update(2000);
    assert(!world.fight.monsters[0].greeted);
    assert(world.radament.state == 1 && world.radament.log == 0 && !world.izual.news);

    // 3. Same think in Sewers Level 3 while hosted_quests is true: greeted cleared, quest untouched.
    world.level = &sewers;
    world.hosted_quests = true;
    run_think(sewers, 9.0f, 5.0f, 3000);
    assert(world.fight.monsters[0].greeted);
    world.act2_update();
    world.act4_update(3000);
    assert(!world.fight.monsters[0].greeted);
    assert(world.radament.state == 1 && world.radament.log == 0 && !world.izual.news);
    world.hosted_quests = false;

    // 4. Non-melee think in Sewers Level 3: clears pending, moves state -> 3, log -> 2,
    //    sets bit 4 on both players, emits ev::QuestNews{9, 2} once, does not touch Izual.
    world.radament.pending = true;
    run_think(sewers, 9.0f, 5.0f, 4000);
    assert(world.fight.monsters[0].greeted);
    world.act2_update();
    world.act4_update(4000);
    assert(!world.fight.monsters[0].greeted);
    assert(!world.radament.pending && world.radament.state == 3 && world.radament.log == 2 && !world.izual.news);
    assert(d2d::rules::quest::bit(lead.character.header.quests[0], d2d::rules::RadamentQuest::kQuest, 4));
    assert(d2d::rules::quest::bit(partner.character.header.quests[0], d2d::rules::RadamentQuest::kQuest, 4));
    assert(lead.events.size() == 1 && partner.events.size() == 1);
    const auto* lead_news = std::get_if<ev::QuestNews>(&lead.events[0]);
    assert(lead_news && lead_news->quest == d2d::rules::RadamentQuest::kQuest && lead_news->state == 2);

    // 5. Subsequent think does not re-emit QuestNews.
    lead.events.clear();
    partner.events.clear();
    run_think(sewers, 9.0f, 5.0f, 5000);
    world.act2_update();
    assert(lead.events.empty() && partner.events.empty());

    std::printf("radament think quest: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_radament_think_quest: %s\n", error.what());
    return 1;
}
