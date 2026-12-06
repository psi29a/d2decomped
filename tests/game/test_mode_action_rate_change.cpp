// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// FUN_005539b0 files a mode's action and end once, at the rate the mode starts at; a later rate change
// (chill, an aura) doesn't refile them. So an action filed at the start still runs after the rate rises
// to one where it would come on the end's tick (rules::mode_action_tick).

#include <ai.hpp>
#include <ai/units.hpp>
#include <gamedata.hpp>
#include <montypes.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <string>
#include <utility>

using namespace d2d::game;

int main() try {
    GameData data;
    d2d::rules::MonType zombie;
    zombie.id = "zombie1"; zombie.base = 0x10; zombie.level = { 4, 4, 4 }; zombie.velocity = 6; zombie.killable = true;
    for (auto& per_difficulty : zombie.diff) per_difficulty.min_hp = per_difficulty.max_hp = 100;
    data.monsters.types = { std::move(zombie) };
    data.mon_npc.resize(1);
    data.mon_npc[0].root = "monsters"; data.mon_npc[0].code = "ZZ"; data.mon_npc[0].base_w = "HTH";
    // A1: 13 frames, its action on frame 12. At rate 256 that's tick 12 of 13; at 307 both are tick 11.
    GameData::AnimTiming attack{ .name = "ZZA1HTH", .speed = 256, .frames = 13 };
    attack.action = 12;
    data.npc_timings.emplace("monsters/ZZ/A1/HTH" + std::string(16, '/'), std::move(attack));
    data.monsters.lvl.resize(10);
    for (auto& row : data.monsters.lvl) row.hit_points = { 50, 50, 50 };
    d2d::rules::Rng rng{ 3 };
    auto monster = make_monster(data, 0, 20.f, 20.f, rng, 0, true);
    assert(data.npc_timing(monster.npc, "A1").frames == 13);
    assert(mode_rate(data, monster, "A1") == 256);

    set_mode(data, monster, "A1", 1000);
    assert(mode_has_action(data, monster, "A1") && monster.mode_until == 1000 + 13 * 40);
    monster.attack_pct = 20;                                   // the rate rises mid-swing
    const int raised = mode_rate(data, monster, "A1");
    assert(raised > 256 && !d2d::rules::mode_action_tick(12, 13, raised));
    assert(mode_has_action(data, monster, "A1"));             // filed at the start: it still strikes

    set_mode(data, monster, "A1", 2000);                       // a swing started at the raised rate files none
    assert(!mode_has_action(data, monster, "A1"));
    std::puts("mode action rate change: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_mode_action_rate_change: %s\n", error.what());
    return 1;
}
