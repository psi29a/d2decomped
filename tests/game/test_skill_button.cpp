// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The control panel's two skill buttons: the icon's colour (FUN_00496be0, tools/emu/skill_button_state.py --dump), and
// the statuses a player meets, through World::hand_statuses. Made-up rows: no game data.
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <skill_button.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::game;

namespace {

struct ColourCase { int status, town, in_town, colour; };
constexpr ColourCase kColours[] = {
#include <skill_button_colour_cases.inc>
};

void check_colours() {
    for (const auto& row : kColours) assert(int(skill_button_colour(row.status, row.town && !row.in_town)) == row.colour);
}

// Each status the button reddens for, as the World leaves it.
void check_world(d2d::test::TestData& fixture) {
    constexpr int kAttack = 0, kBolt = 36, kDelayed = 56, kAura = 98, kArmed = 10;
    fixture.skill(kAttack, "Attack");
    auto& bolt = fixture.skill(kBolt, "Fire Bolt");
    bolt.mana = 10; bolt.manashift = 8;
    fixture.skill(kDelayed, "Meteor").delay = d2d::rules::compile_calc("30", fixture.data.skills.names);
    fixture.skill(kAura, "Might").aura = true;
    fixture.skill(kArmed, "Jab").itype_a[0] = "spea";
    Level field;
    field.ds1 = d2d::ds1::Map(10, 10, 1, 1);
    field.walk.assign(std::size_t(50 * 50), 0);
    World world(&fixture.data, -1, -1);
    world.level = &field;
    world.fight.skill_level = [](int) { return 1; };
    auto& lead = *world.players.front();
    const auto colour = [&](int skill, bool barred = false) {
        lead.character.header.right_skill = std::uint32_t(skill);
        world.hand_statuses(1000);
        return skill_button_colour(world.view().hand_status[1], barred);
    };
    lead.character.stats.values[d2d::d2s::kMana] = 10 * 256;
    assert(colour(kAttack) == IconColour::kPlain && colour(kBolt) == IconColour::kPlain && colour(kDelayed) == IconColour::kPlain);
    assert(colour(kAura) == IconColour::kGold && colour(kArmed) == IconColour::kRed);
    assert(colour(kAttack, true) == IconColour::kRed);                 // Attack has no InTown: red in a town
    lead.character.stats.values[d2d::d2s::kMana] = 10 * 256 - 1;
    assert(colour(kBolt) == IconColour::kRed);                         // out of mana
    lead.skill_delay = 2000;
    assert(colour(kDelayed) == IconColour::kRed && colour(kAttack) == IconColour::kPlain);
}

}  // namespace

int main() try {
    d2d::test::TestData fixture;
    check_colours();
    check_world(fixture);
    std::puts("OK: the skill buttons' colour (FUN_00496be0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_skill_button: %s\n", error.what());
    return 1;
}
