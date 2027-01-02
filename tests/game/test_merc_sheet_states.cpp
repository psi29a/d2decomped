// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Hireling screen's colours (FUN_0048a990) off every state on the merc,
// as World::view gathers them: its own cast's (Frozen Armor's armblue makes
// defense blue while it lasts) and a potion's stats, which count with its
// gear's (a +10 max fire resistance lifts the gold cap off 75).
// Made-up rows (test_data.hpp): the rule, not the game's numbers.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <level.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    constexpr int kFrozenArmor = 40, kMaxFireResist = 40;
    test.skill(kFrozenArmor, "Frozen Armor").aurastate = "frozenarmor";
    test.state("frozenarmor").panel_blue = d2d::rules::kPanelDefense;
    auto& hireling = test.data.mercs[1];
    hireling.npc.code = "GU";
    World world(&test.data, -1, -1);
    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);
    world.level = &open;
    world.fight.enter(&open);
    auto& actor = *world.actor;
    actor.player.x = 8; actor.player.y = 8;
    Monster merc;
    merc.type = 1;
    merc.hit_points = merc.stats.hit_points = 100;
    merc.unit.x = 14; merc.unit.y = 8;
    actor.merc = merc;
    actor.merc_npc = &hireling.npc;
    actor.merc_st.resist = 90;                                // over 75: its fire resistance shows at the cap

    auto view = world.view();
    assert(view.merc_sheet && view.merc_sheet->colour[6] == 0);
    assert(view.merc_sheet->res[0] == 75 && view.merc_sheet->colour[7] == 4);

    actor.merc_buff = { kFrozenArmor, 1, 1000 };
    view = world.view();
    assert(view.merc_sheet->colour[6] == 3);
    world.now = 1000;                                         // run out
    view = world.view();
    assert(view.merc_sheet->colour[6] == 0);

    actor.merc_potion_states.push_back({ { { kMaxFireResist, 10 } }, 2000, "resistfire" });
    view = world.view();
    assert(view.merc_sheet->res[0] == 85 && view.merc_sheet->colour[7] == 4);
    actor.merc_st.resist = 80;
    view = world.view();
    assert(view.merc_sheet->res[0] == 80 && view.merc_sheet->colour[7] == 0);

    std::puts("ok: merc sheet states");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
