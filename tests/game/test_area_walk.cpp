// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A skill's area walk (FUN_0056e780: the curses' do 30, Confuse, Attract), as tools/emu/area_walk.py runs game.exe's:
// `--area-walk` reads its cases (`px py r n (ux uy) x n`, subtiles) and prints each with the units in reach, in order
// (rules::area_reach: dx^2 + dy^2 <= r^2 on whole subtiles, radius 0 included). Without arguments, on made-up rows
// (no game data): a curse and Static Field through the real Fight::spot take a monster by its subtile, not its exact
// spot.

#include <ai/units.hpp>
#include <case_input.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <monsters.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iostream>
#include <sstream>
#include <string>
#include <string_view>

using namespace d2d::game;

namespace {

int area_cases() {
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        std::istringstream fields(line);
        int point_x = 0, point_y = 0, radius = 0, count = 0;
        constexpr int kMaxUnits = 256;   // area_walk.py's lines hold 1..8
        if (!(fields >> point_x >> point_y >> radius) || !d2d::test::read_in(fields, count, 0, kMaxUnits)) { std::fprintf(stderr, "malformed case: %s\n", line.c_str()); return 1; }
        std::string out;
        for (int k = 0; k < count; ++k) {
            int unit_x = 0, unit_y = 0;
            if (!(fields >> unit_x >> unit_y)) { std::fprintf(stderr, "malformed case: %s\n", line.c_str()); return 1; }
            if (d2d::rules::area_reach(unit_x - point_x, unit_y - point_y, radius)) out += (out.empty() ? "" : " ") + std::to_string(k);
        }
        std::printf("%s | %s\n", line.c_str(), out.empty() ? "-" : out.c_str());
    }
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1 && std::string_view(argv[1]) == "--area-walk") return area_cases();
    using d2d::rules::area_reach;
    assert(area_reach(3, 4, 5) && !area_reach(4, 4, 5) && area_reach(0, 0, 0) && !area_reach(1, 0, 0));
    // Made-up rows (test_data.hpp): a curse of radius 3 and Static Field of radius 5 through the real Fight::spot; a
    // monster at the radius subtile's far edge (out by its exact spot, in by its subtile) and one a subtile further.
    d2d::test::TestData test;
    constexpr int kCurse = 66, kStaticField = 42, kZombie = 1;
    auto& curse = test.skill(kCurse, "Amplify Damage");
    curse.srvdofunc = d2d::rules::ServerDoFunction::kCurse;
    curse.auratarget = "amplifydamage";
    curse.aurarange.code = { { d2d::rules::Calc::Const, 3 } };
    curse.auralen.code = { { d2d::rules::Calc::Const, 100 } };
    test.state("amplifydamage", true);
    auto& field = test.skill(kStaticField, "Static Field");
    field.srvdofunc = d2d::rules::ServerDoFunction::kStaticField;
    field.aurarange.code = { { d2d::rules::Calc::Const, 5 } };
    field.calc[0].code = { { d2d::rules::Calc::Const, 25 } };
    test.monster(kZombie, "zombie1").can_walk = true;
    World world(&test.data, -1, -1);
    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);                   // 80 x 80 subtiles, nothing blocked
    open.walk.assign(80 * 80, 0);
    world.level = &open;
    auto& fight = world.fight;
    fight.enter(&open);
    auto& actor = *world.actor;
    const auto place = [&](float x, float y, int id) {
        auto& foe = fight.monsters.emplace_back();
        foe.type = kZombie; foe.id = id; foe.stats.hit_points = foe.hit_points = 100; foe.mode = "NU";
        foe.unit.x = x; foe.unit.y = y;
    };
    // The curse round the cast point at subtile (20, 20)'s west edge.
    fight.skill_level = [](int id) { return id == kCurse ? 1 : 0; };
    const float point_x = (20 + 0.01f) / 5, point_y = (20 + 0.5f) / 5;
    place((20 + 3 + 0.99f) / 5, point_y, 901);
    place((20 + 4 + 0.01f) / 5, point_y, 902);
    assert(std::hypot(fight.monsters[0].unit.x - point_x, 0.f) * 5 > 3.f);   // out by the exact spots
    actor.cast_x = point_x; actor.cast_y = point_y;
    const std::uint32_t now = 400000;
    fight.spot(curse, now, fight.player_caster(kCurse));
    const auto cursed = [&](std::size_t index) { return fight.monsters[index].curse.skill == kCurse && now < fight.monsters[index].curse.until; };
    std::printf("curse radius 3: edge cursed %d, beyond cursed %d\n", int(cursed(0)), int(cursed(1)));
    assert(cursed(0) && !cursed(1));
    // Static Field round the caster (FUN_0056b7e0), the caster at subtile (40, 40)'s west edge.
    fight.monsters.clear();
    fight.skill_level = [](int id) { return id == kStaticField ? 1 : 0; };
    actor.player.x = (40 + 0.01f) / 5; actor.player.y = (40 + 0.5f) / 5;
    place((40 + 5 + 0.99f) / 5, actor.player.y, 951);
    place((40 + 6 + 0.01f) / 5, actor.player.y, 952);
    fight.spot(field, now + 40, fight.player_caster(kStaticField));
    std::printf("Static Field radius 5: edge life %d, beyond life %d\n", fight.monsters[0].hit_points, fight.monsters[1].hit_points);
    assert(fight.monsters[0].hit_points < 100 && fight.monsters[1].hit_points == 100);
    std::puts("OK: a curse's walk and Static Field's take each unit by its subtile, dx^2 + dy^2 <= r^2 (FUN_0056e780, FUN_0056b7e0)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_area_walk: %s\n", error.what());
    return 1;
}
