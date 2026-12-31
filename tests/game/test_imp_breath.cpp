// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A client shows Imp Inferno's flame each frame of its mode (FUN_004af4c0), on made-up rows.

#include "../test_data.hpp"

#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

namespace {

constexpr int kImpInferno = 4;
constexpr std::uint32_t kStart = 40'000;

struct Rig {
    d2d::test::TestData made;
    Level field;
    World world{ &made.data, 5, 5 };
    Fight& fight = world.fight;
    World::Player& actor = *world.actor;

    explicit Rig(int level_id) {
        const auto calc = [&](const char* text) { return d2d::rules::compile_calc(text, made.data.skills.names); };
        const auto missile = [&](const char* name, int id, int range, int vel) {
            auto& row = made.data.missiles[name];
            row.name = name; row.id = id; row.range = range; row.vel = vel;
        };
        missile("impinfernoflame1", 398, 80, 20);
        auto& imp = made.skill(kImpInferno, "Imp Inferno");
        imp.clt_do_func = 71; imp.clt_missile_abc[0] = "impinfernoflame1";
        imp.clt_calc = { calc("8"), calc("0"), {} };
        made.data.missiles["impinfernoflame1"].param2 = 16;
        field.id = level_id;
        field.ds1 = d2d::ds1::Map(16, 16, 1, 1);
        field.walk.assign(80 * 80, 0);
        world.level = &field;
        fight.enter(&field);
        fight.skill_level = [](int) { return 6; };
        actor.player.x = actor.player.y = 8.1f;
        actor.character.stats.values[d2d::d2s::kLife] = 100 << 8;
    }
};

}  // namespace

int main() try {
    // An imp's breath: a flame each client frame, its server's one in three hidden.
    {
        Rig rig(d2d::rules::level_ids::kBloodMoor);
        rig.made.monster(0, "imp1");
        Monster imp;
        imp.type = 0; imp.id = 77; imp.skill = kImpInferno; imp.mode = "SC";
        imp.unit.x = imp.unit.y = 4.1f;
        imp.hit_points = imp.stats.hit_points = 100;
        imp.set_life_fine(100 << 8);
        imp.unit.mode_ms = kStart;
        imp.breath_aim = { kStart, std::pair{ 8.1f, 4.1f } };
        for (int frame = 0; frame < 9; ++frame) {
            rig.fight.pending.clear();
            rig.fight.monster_shows(imp, kStart + std::uint32_t(frame) * 40);
            assert(rig.fight.pending.size() == 1);
            const auto& flame = rig.fight.pending[0];
            assert(flame.visual_only && flame.velocity_x > 0 && flame.motion.position[2] == 8 && flame.motion.velocity[2] < 0);
        }
        std::puts("OK: Imp Inferno's flame each frame");
    }
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_imp_breath: %s\n", error.what());
    return 1;
}
