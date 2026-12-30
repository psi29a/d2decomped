// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A laying spider's goo (tools/emu/spider_goo.py): each new subtile it walks on lays a spidergoolay behind it by its
// facing (FUN_005ce4f0), which leaves the goo where it ends (hit 15); the goo holds who steps in it to the slowest walk
// for 20 frames, unhurt, and stays (hit 16). A spider turned to the player's side holds monsters.

#include "../test_data.hpp"

#include <ai.hpp>
#include <ai/units.hpp>
#include <cues.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {
struct Rig {
    d2d::test::TestData made;
    Level field;
    World world{ &made.data, 5, 5 };
    Fight& fight = world.fight;
    Rig() {
        auto& data = made.data;
        made.monster(0, "arach1");
        made.monster(1, "fallen");
        made.skill(173, "SpiderLay").calc[3] = d2d::rules::compile_calc("20", data.skills.names);
        auto& goo = data.missiles["spidergoo"];
        goo.name = "spidergoo"; goo.range = 200; goo.size = 3; goo.hit_func = 16; goo.last_collide = true;
        auto& lay = data.missiles["spidergoolay"];
        lay.name = "spidergoolay"; lay.range = 16; lay.vel = 1; lay.size = 1; lay.hit_func = 15; lay.always_explode = true;
        lay.hit_sub_info = lay.explosion = &goo;
        field.id = d2d::rules::level_ids::kSpiderCave;
        field.ds1 = d2d::ds1::Map(16, 16, 1, 1);
        field.walk.assign(80 * 80, 0);
        world.level = &field;
        fight.enter(&field);
        fight.monsters.clear();
        auto& hero = *world.actor;
        hero.player.x = hero.player.y = 4.1f;
        hero.character.stats.values[d2d::d2s::kLife] = hero.character.stats.values[d2d::d2s::kMaxLife] = 100 << 8;
    }
    Monster& monster(int type, int id, float x, float y) {
        auto& made_one = fight.monsters.emplace_back();
        made_one.type = type; made_one.id = id; made_one.unit.x = x; made_one.unit.y = y;
        made_one.hit_points = made_one.stats.hit_points = 1000;
        made_one.set_life_fine(1000 << 8);
        made_one.frozen_until = ~0u;
        return made_one;
    }
};
}  // namespace

int main() try {
    using d2d::rules::spider_lay_offset;
    assert(spider_lay_offset(0) == std::pair(-2, -2) && spider_lay_offset(60) == std::pair(-2, -2) && spider_lay_offset(59) == std::pair(-2, 0));
    assert(spider_lay_offset(4) == std::pair(0, -2) && spider_lay_offset(20) == std::pair(2, 0) && spider_lay_offset(36) == std::pair(0, 2));
    {
        Rig rig;
        auto& spider = rig.monster(0, 9, 5.1f, 5.1f);
        spider.mode = "WL";
        spider.unit.facing.now = 20;
        std::vector<Missile> laid;
        const auto walks = [&](int subtiles, std::uint32_t now) {
            const int from_x = spider.unit.x.subtile(), from_y = spider.unit.y.subtile();
            spider.unit.x = float(spider.unit.x) + float(subtiles) / 5;
            spider_lays(rig.made.data, spider, from_x, from_y, now, laid);
            return laid.size();
        };
        assert(walks(1, 1000) == 0);                    // not laying
        spider.laid_until = 5000;
        assert(walks(0, 1000) == 0);                    // the same subtile
        assert(walks(1, 1000) == 2 && walks(1, 1040) == 4);
        spider.mode = "A1";
        assert(walks(1, 1080) == 4);
        spider.mode = "WL";
        assert(walks(1, 5000) == 4);                    // over
        // The server's, unseen, and the client's own at velocity 3 (FUN_004e2d40), which holds no one.
        const auto& held = laid[0];
        const auto& goo = laid[1];
        assert(int(std::floor(held.x * 5)) == 25 + 2 + 2 && held.goo_frames == 20 && held.owner == 9 && held.velocity_x > 0 && held.velocity_y == 0);
        assert(held.unseen && !held.visual_only && !goo.unseen && goo.visual_only && goo.goo_frames == 0);
        assert(goo.x == held.x && goo.y == held.y && std::abs(goo.velocity_x - 3 * held.velocity_x) < 1e-3f);
        // Each with spider_web_1 on the spider, where it stands (FUN_004e2d40), once.
        rig.fight.missiles.push_back(held);
        rig.fight.missiles.push_back(goo);
        const auto webs = [&] {
            return std::ranges::count_if(rig.fight.cues.due, [&](const auto& cue) { return cue.sound == 0x726 && cue.unit == unit_key(kSoundOnMonster, 9) && cue.x == float(spider.unit.x) && cue.y == float(spider.unit.y); });
        };
        static_cast<void>(rig.fight.flight_sounds(1000));
        static_cast<void>(rig.fight.flight_sounds(1040));
        assert(webs() == 1 && std::ranges::count(rig.fight.cues.due, 0x726, &Cues::Cue::sound) == 1);
        // A revived one's too, which is its player's pet and none of the level's.
        rig.world.actor->pets.emplace_back().monster = spider;
        const Monster revived = spider;
        rig.fight.monsters.clear(); rig.fight.missiles.clear(); rig.fight.cues.due.clear();
        rig.fight.missiles.push_back(held);
        static_cast<void>(rig.fight.flight_sounds(1080));
        assert(rig.fight.cues.due.size() == 1);
        const auto& web = rig.fight.cues.due.front();
        assert(web.sound == 0x726 && web.unit == unit_key(kSoundOnMonster, 9) && web.x == float(revived.unit.x) && web.y == float(revived.unit.y) && web.x != held.x);
        // Both fly out their Range: the client's puddle is seen where it ends, the server's, which holds, is not.
        rig.fight.monsters.push_back(revived);
        rig.fight.monsters.back().frozen_until = ~0u;
        rig.fight.missiles.clear();
        rig.fight.missiles.push_back(held);
        rig.fight.missiles.push_back(goo);
        for (std::uint32_t now = 1000; now <= 1000 + 20 * 40; now += 40) rig.world.tick({}, now, now - 40);
        int seen = 0, unseen = 0;
        float shown_end = 0, held_end = 0;
        for (const auto& missile : rig.fight.missiles) {
            if (missile.info->name != "spidergoo") continue;
            if (missile.unseen) { assert(!missile.visual_only); held_end = missile.x; ++unseen; }
            else { assert(missile.visual_only); shown_end = missile.x; ++seen; }
        }
        assert(seen == 1 && unseen == 1);
        assert(std::abs((shown_end - held.x) - 3 * (held_end - held.x)) < 0.2f && held_end > held.x);
        std::puts("OK: a laying spider's trail and its sound, a revived one's too");
    }
    for (const bool turned : { false, true }) {
        Rig rig;
        auto& fight = rig.fight;
        auto& hero = *rig.world.actor;
        rig.monster(0, 9, 8.1f, 8.1f).align = turned ? 2 : 0;
        rig.monster(1, 10, 4.1f, 4.5f);
        Missile lay{ &rig.made.data.missiles.at("spidergoolay"), 4.1f, 4.3f, 0, 0, 0, 1000, 1000 + 16 * 40, {} };
        lay.owner = 9; lay.owner_align = turned ? 2 : 0; lay.goo_frames = 20; lay.level = 1;
        fight.missiles.push_back(lay);
        std::uint32_t now = 1000;
        const auto life = hero.character.stats.get(d2d::d2s::kLife);
        const auto goo_there = [&] { return std::ranges::count_if(fight.missiles, [](const Missile& missile) { return missile.info->name == "spidergoo"; }); };
        std::uint32_t hero_ends = 0, monster_ends = 0, begun = 0, first_end = 0;
        for (int frame = 0; frame < 60; ++frame) {
            now += 40;
            rig.world.tick({}, now, now - 40);
            if (begun == 0 && (hero.slow_until > now || fight.monsters[1].slow_until > now)) {
                begun = now;
                first_end = std::max(hero.slow_until, fight.monsters[1].slow_until);
            }
            hero_ends = std::max(hero_ends, hero.slow_until);
            monster_ends = std::max(monster_ends, fight.monsters[1].slow_until);
        }
        // LastCollide: a goo passes the unit it struck last by, so one alone in it is held once.
        assert(goo_there() >= 1 && begun > 1000);
        assert((hero_ends > 0) == !turned && (monster_ends > 0) == turned);
        assert(first_end == begun + 20 * 40);
        if (!turned) assert(hero.slow_speed == 100 && hero.slow_rate == 0 && hero.character.stats.get(d2d::d2s::kLife) == life);
    }
    std::puts("OK: the goo holds its foes");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_spider_goo: %s\n", error.what());
    return 1;
}
