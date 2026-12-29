// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Baal Taunt's control (do 34, FUN_005b04a0; the client's do 56, FUN_004d6130) over its whole life: the runs it lays
// a submissile on and which one, and the runs those hit on (hit 58 / 59: as they're laid and again a frame on, the
// second unseen), as game.exe's own code has them (tools/emu/missile_do_34.py inc). Its first run has
// 0 frames passed (FUN_0064a3b0), and a monster's missile first runs at age 0 here, in the tick that makes it: a cast
// through the real Fight::world checks that. Made-up rows, so it runs in CI.

#include <ai.hpp>
#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <missile_flight.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct Life {
    int first, every_one, every_two;
    bool sub_one, sub_two;
    int range, subtile_x, row;
    std::vector<int> frames;                                          // after the one it's made in: its runs, from 1
    std::vector<int> hits;                                            // the runs its submissiles hit on
    int bolts, aim_x, aim_y;                                          // what each hit sends, the first one's way in subtiles
};
const std::vector<Life> kLives{
#include <missile_do_34_cases.inc>
};

constexpr int kSkill = 100, kCaster = 0x20;
constexpr std::uint32_t kStart = 4000;

Level open_level() {
    Level level;
    level.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    level.walk.assign(80 * 80, 0);
    return level;
}

struct Seen { std::vector<int> lays, hits; };

// The runs a life's control lays on and its submissiles hit on, the control's first at age 0.
Seen runs_of(const Level& level, const Life& life) {
    GameData::MissileInfo control, one, two, bolt;
    control.srv_do = 34;
    control.range = life.range;
    control.param1 = life.first; control.param2 = life.every_one; control.param3 = life.every_two;
    control.subs = { life.sub_one ? &one : nullptr, life.sub_two ? &two : nullptr };
    one.range = two.range = 1;                                        // rows 654 and 655's
    one.hit_func = 58; two.hit_func = 59;
    one.hit_par1 = 10; two.hit_par1 = 2;
    one.hit_sub_info = two.hit_sub_info = &bolt;
    bolt.range = 1000;
    bolt.param1 = bolt.param2 = 1;
    Missile made;
    made.info = &control;
    made.owner = 7;                                                   // hits 58 and 59 lay nothing without one
    made.x = (float(life.subtile_x) + 0.5f) / 5; made.y = 8.1f;
    made.born = kStart; made.dies = kStart + std::uint32_t(life.range) * 40;
    const int from_x = life.subtile_x, from_y = 40;
    std::vector<Missile> missiles;
    missiles.push_back(std::move(made));
    std::array<Foe, 1> foes{};
    foes[0].x = foes[0].y = 30.f;
    d2d::rules::Rng rng(7);
    Seen found;
    for (int run = 1; run <= life.range + 2; ++run) {
        const std::uint32_t now = kStart + std::uint32_t(run - 1) * 40;
        missiles_update(level, missiles, foes, rng, now, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                        [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {});
        int bolts = 0, seen = 0;
        for (const auto& missile : missiles) {
            if (missile.born != now) continue;
            if (missile.info == &one || missile.info == &two) {
                assert(missile.info == (life.row == 2 ? &two : &one));
                found.lays.push_back(run);
            }
            if (missile.info != &bolt) continue;
            if (bolts == 0 || (!missile.unseen && seen == 0)) {       // a hit's first: the way game.exe sends it, one on its own spot a subtile on
                const bool own = life.aim_x == 0 && life.aim_y == 0;
                assert(missile.aim_at);
                assert(int(std::floor(missile.aim_at->first * 5)) - from_x == life.aim_x + own);
                assert(int(std::floor(missile.aim_at->second * 5)) - from_y == life.aim_y + own);
            }
            ++bolts;
            seen += !missile.unseen;
        }
        // The client's submissile hits as it's laid and is gone: only those bolts show.
        const bool lays = !found.lays.empty() && found.lays.back() == run;
        assert(seen == (lays ? life.bolts : 0));
        assert(bolts % std::max(life.bolts, 1) == 0);
        for (int hit = 0; hit < bolts; hit += std::max(life.bolts, 1)) found.hits.push_back(run);
    }
    return found;
}

// Row 546's own numbers, cast by a monster at a player through Fight::world: the ticks after the cast's do it lays on.
std::vector<int> cast_at(float player_x, const std::string& want) {
    d2d::test::TestData test;
    auto& data = test.data;
    data.monsters.types.resize(0x40);
    data.mon_npc.resize(0x40);
    test.mon_level(1, 100, 10, 10, 10);
    auto& skill = test.skill(kSkill, "Taunt");
    skill.srvdofunc = d2d::rules::ServerDoFunction::kMissileAtTarget;
    skill.srvmissilea = "control";
    for (const char* name : { "one", "two" }) {
        auto& sub = data.missiles[name];
        sub.name = name;
        sub.range = 1000;
    }
    auto& control = data.missiles["control"];
    control.name = "control";
    control.srv_do = 34;
    control.range = 75;
    control.param1 = 25; control.param2 = 3; control.param3 = 45;
    control.subs = { &data.missiles["one"], &data.missiles["two"] };
    auto& type = test.monster(kCaster, "caster");
    type.skill[0] = "Taunt";
    type.sk_mode[0] = "SC";
    type.sk_lvl[0] = 1;
    World world(&data, -1, -1);
    auto level = open_level();
    level.id = 1;
    world.level = &level;
    auto& fight = world.fight;
    fight.enter(&level);
    world.actor->player.x = player_x; world.actor->player.y = 6.1f;
    auto& values = world.actor->character.stats.values;
    values[d2d::d2s::kLife] = values[d2d::d2s::kMaxLife] = 10000 << 8;
    d2d::rules::Rng spawn{ 0x5eed };
    auto caster = make_monster(data, kCaster, 4.1f, 4.1f, spawn, 0);
    caster.npc.root = "monsters"; caster.npc.code = "XX"; caster.npc.base_w = "HTH";
    std::string key = "monsters/XX/SC/HTH";
    for (const auto& component : caster.npc.comp) key += "/" + component;
    data.npc_timings.emplace(key, GameData::AnimTiming{ .name = "XXSCHTH", .speed = 256, .frames = 16, .action = 5 });
    caster.aware = true;
    caster.next_act = kStart + 100000;
    set_mode(data, caster, "SC", kStart);
    caster.skill = kSkill;
    fight.missiles.clear(); fight.pending.clear(); fight.monsters.clear();
    fight.monsters.push_back(std::move(caster));
    const Crowd crowd;
    std::vector<int> found;
    int made = -1;
    std::size_t laid = 0;
    for (int tick = 0; tick < 120; ++tick) {
        fight.world(true, kStart + std::uint32_t(tick) * 40, 0.04f, crowd);
        const auto count_of = [&](const std::string& name) {
            return std::size_t(std::ranges::count_if(fight.missiles, [&](const Missile& missile) { return missile.info && missile.info->name == name; }));
        };
        if (made < 0 && count_of("control") > 0) made = tick;
        assert(count_of(want == "one" ? "two" : "one") == 0);
        if (count_of(want) > laid) found.push_back(tick - made);
        laid = count_of(want);
    }
    assert(made > 0);
    return found;
}

}  // namespace

int main() try {
    const auto level = open_level();
    std::size_t lays = 0;
    for (const auto& life : kLives) {
        const auto found = runs_of(level, life);
        if (found.lays != life.frames) {
            std::printf("FAIL: Param1..3 %d %d %d, Range %d, x %d: d2d first lays on run %d of %zu, game.exe %d of %zu\n", life.first, life.every_one, life.every_two,
                        life.range, life.subtile_x, found.lays.empty() ? 0 : found.lays.front(), found.lays.size(), life.frames.empty() ? 0 : life.frames.front(), life.frames.size());
            return 1;
        }
        if (found.hits != life.hits) {
            std::printf("FAIL: Param1..3 %d %d %d, Range %d, x %d: d2d's submissiles hit %zu times from run %d, game.exe's %zu from %d\n", life.first, life.every_one,
                        life.every_two, life.range, life.subtile_x, found.hits.size(), found.hits.empty() ? 0 : found.hits.front(), life.hits.size(),
                        life.hits.empty() ? 0 : life.hits.front());
            return 1;
        }
        lays += found.lays.size();
    }
    // The first run is in the tick that makes it, with none passed, so the ticks after it are the frames passed.
    const std::vector<int> even{ 27, 30, 33, 36, 39, 42, 45, 48, 51, 54, 57, 60, 63, 66, 69, 72 };
    assert(cast_at(7.3f, "one") == even);                             // subtile x 36
    assert(cast_at(7.1f, "two") == std::vector<int>{ 45 });           // 35
    std::printf("OK: %zu lives, %zu submissiles, on game.exe's runs; a monster's cast first runs with none passed\n", kLives.size(), lays);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_missile_do_34: %s\n", error.what());
    return 1;
}
