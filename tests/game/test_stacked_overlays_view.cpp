// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Maul's and Feral Rage's charges reach the View (FUN_004d9480 reads the state list's stat 0xa9 and the skill's calc2):
// the screen's player's and another player's, over the LAN wire too, and none once the state runs out.
// Made-up rows (test_data.hpp): the rule, not the game's numbers.

#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <replication.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <ds1.hpp>
#include <world/view.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    constexpr int kMaul = 233;
    auto& skill = test.skill(kMaul, "Maul");
    skill.srvdofunc = d2d::rules::ServerDoFunction::kStackingStrike;
    skill.aurastate = "maul";
    skill.auralen = d2d::rules::compile_calc("10", test.data.skills.names);
    skill.calc[1] = d2d::rules::compile_calc("4", test.data.skills.names);
    test.state("maul").set_func = 16;
    World world(&test.data, -1, -1);
    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);
    world.level = &open;
    world.fight.enter(&open);
    world.fight.skill_level = [](int) { return 1; };
    world.fight.skill_base = world.fight.skill_level;
    auto& actor = *world.actor;
    actor.player.x = 8; actor.player.y = 8;

    assert(world.view().stacks == View::Stacks{});
    world.fight.frenzy(skill, world.now);
    world.fight.frenzy(skill, world.now);
    assert((world.view().stacks == View::Stacks{ 2, 4 }));

    // Another player with three of them: its own, not ours.
    auto& beside = world.add_player();
    beside.player.x = 8.5f; beside.player.y = 8;
    world.act_as(beside);
    for (int hit = 0; hit < 3; ++hit) world.fight.frenzy(skill, world.now);
    world.act_as(actor);
    const auto view = world.view();
    assert((view.stacks == View::Stacks{ 2, 4 }));
    assert(view.others.size() == 1 && (view.others[0].stacks == View::Stacks{ 3, 4 }));

    ViewEncoder encoder;
    View joined;
    assert(apply_view(test.data, encode_view(test.data, view, encoder), joined));
    assert(joined.stacks == view.stacks && joined.others.size() == 1 && joined.others[0].stacks == view.others[0].stacks);

    world.now += 400;   // past auralen: the state is gone
    const auto after = world.view();
    assert(after.stacks == View::Stacks{} && after.others.size() == 1 && after.others[0].stacks == View::Stacks{});
    assert(apply_view(test.data, encode_view(test.data, after, encoder), joined));
    assert(joined.stacks == View::Stacks{} && joined.others[0].stacks == View::Stacks{});
    std::printf("OK: Maul charges reach the View, another player's too, over the wire\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
