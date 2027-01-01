// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A joined game's ask before a skill goes to the host (FUN_004610c0 -> FUN_004d9fc0): skilldelay is the host's
// state 121 on our player, the client's own guard (min(delay, 12) frames from its do, FUN_004c6680 at 0x4c68b8)
// turns any status 0 into 8, and AttackNoMana asks Attack in its place; before that the click passes the gate on the
// client's own copy of the mode (FUN_00464600). Synthetic rows: no game data.
#include <character.hpp>
#include <client/ask.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    d2d::test::TestData fixture;
    fixture.skill(0, "Attack");
    auto& bolt = fixture.skill(36, "Fire Bolt");
    bolt.mana = 2;
    auto& meteor = fixture.skill(56, "Meteor");
    meteor.mana = 2;
    meteor.delay = d2d::rules::compile_calc("30", fixture.data.skills.names);
    auto& bash = fixture.skill(126, "Bash");
    bash.attack_no_mana = true;
    bash.mana = 50;
    Level field;
    field.ds1 = d2d::ds1::Map(10, 10, 1, 1);
    field.walk.assign(std::size_t(50 * 50), 0);
    World world(&fixture.data, -1, -1);
    world.level = &field;
    world.fight.skill_level = [](int) { return 1; };
    auto& lead = *world.players.front();
    world.fight.act_as(lead);
    lead.character.stats.values[d2d::d2s::kMana] = 10 << 8;

    const ChargedSkill none;
    auto ask = client_ask(world.fight, 56, none, false, 0, 1000);
    assert(ask.skill == 56 && ask.status == 0);
    ask = client_ask(world.fight, 56, none, true, 0, 1000);           // the host's skilldelay: a skill with a delay waits
    assert(ask.status == 8);
    assert(client_ask(world.fight, 36, none, true, 0, 1000).status == 0);   // one without goes
    lead.skill_delay = 5000;                                         // the World's own stands aside
    assert(client_ask(world.fight, 56, none, false, 0, 1000).status == 0 && lead.skill_delay == 5000);
    // The client's guard: any 0 an 8, Fire Bolt's too, till it runs out.
    assert(client_ask(world.fight, 36, none, false, 1200, 1000).status == 8);
    assert(client_ask(world.fight, 36, none, false, 1200, 1200).status == 0);
    // Bash with too little mana: Attack in its place; under the guard Attack's 0 is an 8 too.
    ask = client_ask(world.fight, 126, none, false, 0, 1000);
    assert(ask.skill == 0 && ask.status == 0);
    assert(client_ask(world.fight, 126, none, false, 1200, 1000).status == 8);
    // The skill picker's colour is this status an icon at a time (FUN_004aa3a0 -> FUN_004d9fc0): no Attack in an
    // AttackNoMana skill's place, and a charged entry by its own level, at no mana, with the same delay and guard.
    assert(client_status(world.fight, 126, none, false, 0, 1000) == 1);
    d2d::d2s::Item wand;
    wand.id = 7;
    wand.location = d2d::d2s::item_location::kEquipped;
    wand.slot = d2d::d2s::body_location::kRightArm;
    wand.props = { d2d::d2s::ItemProp{ .stat = d2d::d2s::kChargedSkill, .param = 56 << 6 | 1, .value = 5 << 8 | 3 } };
    lead.character.items = { wand };
    const ChargedSkill entry = charged_skills(lead.character.items).at(0);
    lead.character.stats.values[d2d::d2s::kMana] = 0;
    assert(client_status(world.fight, 56, none, false, 0, 1000) == 1);      // the character's own Meteor: no mana
    assert(client_status(world.fight, 56, entry, false, 0, 1000) == 0);
    assert(client_status(world.fight, 56, entry, true, 0, 1000) == 8);      // the cast delay reddens the entry
    assert(client_status(world.fight, 56, entry, false, 1200, 1000) == 8);  // and so does the guard
    assert(lead.item_charge.item == -1 && lead.skill_delay == 5000);        // nothing kept
    lead.character.stats.values[d2d::d2s::kMana] = 10 << 8;

    // Meteor's 30 frames: the guard is 12 of them; a 5-frame delay its own 5.
    assert(client_skill_guard(1000 + 30 * 40, 1000) == 1000 + 12 * 40);
    assert(client_skill_guard(1000 + 5 * 40, 1000) == 1000 + 5 * 40);
    assert(client_skill_guard(900, 1000) == 0);
    // A cast at the ground plays no mode on a joined client: its send takes the guard its do would have set, from
    // the SC mode's action frame (none drawn on these made-up rows: at once).
    assert(world.fight.ground_cast_guard(56, 1000) == 1000 + 12 * 40);
    assert(world.fight.ground_cast_guard(36, 1000) == 0);   // Fire Bolt: no delay, no guard
    // Before it asks, the click passes the gate on the client's own copy of the mode (FUN_00464600, Fight::press_open):
    // standing it goes; in the swing a joined client plays for show (display_swing) it doesn't, till that ends.
    assert(lead.pmode < 0 && world.fight.press_open(3000));
    world.display_swing(0, lead.player.x + 1, lead.player.y, 3000);
    assert(lead.pmode >= 0 && !world.fight.press_open(3000));
    std::uint32_t frame_ms = 3000;
    for (const auto end = lead.pmode_until + 400; lead.pmode >= 0 && frame_ms < end; frame_ms += 40) world.fight.player_modes(false, frame_ms, 0.04f);
    assert(lead.pmode < 0 && world.fight.press_open(frame_ms));
    std::puts("OK: the client gates on its own mode, asks with the host's skilldelay, its own 12-frame guard and AttackNoMana (FUN_00464600, FUN_004610c0, FUN_004c6680)");
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
