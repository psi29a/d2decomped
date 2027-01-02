// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The control panel's two skill buttons: the icon's colour (FUN_00496be0, tools/emu/skill_button_state.py --dump), the
// count on Throw's and Left Hand Throw's (FUN_004a9690, tools/emu/skill_button_count.py --dump), and the statuses a
// player meets, through World::hand_statuses. Made-up rows: no game data.
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <skill_button.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <tuple>
#include <vector>

using namespace d2d::game;

namespace {

struct ColourCase { int status, town, in_town, colour; };
constexpr ColourCase kColours[] = {
#include <skill_button_colour_cases.inc>
};

struct CountCase { int skill; const char* right; int right_count; const char* left; int left_count, wielded, drawn; };
constexpr CountCase kCounts[] = {
#include <skill_button_count_cases.inc>
};

// The oracle's KINDS.
struct Kind { const char* code; bool weapon, throws, stacks; };
constexpr Kind kKinds[] = {
    { "jav", true, true, true }, { "opl", true, true, true }, { "one", true, true, false }, { "bow", true, false, true },
    { "hax", true, false, false }, { "arr", false, false, true }, { "odd", false, true, true }, { "buc", false, false, false },
};

void check_colours() {
    for (const auto& row : kColours) assert(int(skill_button_colour(row.status, row.town && !row.in_town)) == row.colour);
}

void check_counts(d2d::test::TestData& fixture) {
    namespace body = d2d::d2s::body_location;
    for (const auto& kind : kKinds) {
        fixture.data.rules.item_info[kind.code].type = kind.weapon ? "weap" : "misc";
        fixture.data.rules.item_base[kind.code].stackable = kind.stacks;
        if (kind.throws) fixture.data.thrown[kind.code] = "missile";
    }
    for (const auto& row : kCounts) {
        std::vector<d2d::d2s::Item> items;
        for (const auto& [code, count, slot, hand] : { std::tuple{ row.right, row.right_count, body::kRightArm, 1 }, std::tuple{ row.left, row.left_count, body::kLeftArm, 2 } }) {
            if (!*code) continue;
            auto& item = items.emplace_back();
            item.code = code;
            item.location = d2d::d2s::item_location::kEquipped;
            item.slot = slot;
            item.quantity = count;
            item.wielded = row.wielded == hand;
        }
        assert(throw_count(fixture.data, items, row.skill) == row.drawn);
    }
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

// A skill only gear gives is at level 0 once it's off: the button's hand goes to Attack (FUN_00496cf0, SkillBar::drop_gone).
void check_lost(d2d::test::TestData& fixture) {
    constexpr int kSorceress = 1, kWarCry = 154;
    auto& cry = fixture.skill(kWarCry, "War Cry");
    cry.cls = "bar";
    Character character;
    character.character_class = kSorceress;
    auto& helm = character.items.emplace_back();
    helm.location = d2d::d2s::item_location::kEquipped;
    helm.slot = d2d::d2s::body_location::kHead;
    helm.props = { { .stat = 97, .param = kWarCry, .value = 3 } };
    assert(skill_level(fixture.data, character, kWarCry, {}) > 0);
    character.items.clear();
    assert(skill_level(fixture.data, character, kWarCry, {}) == 0);
    assert(skill_level(fixture.data, character, 0, {}) == 1);           // Attack stays
}

}  // namespace

int main() try {
    d2d::test::TestData fixture;
    check_colours();
    check_counts(fixture);
    check_world(fixture);
    check_lost(fixture);
    std::puts("OK: the skill buttons' colour and Throw's count (FUN_00496be0, FUN_004a9690)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_skill_button: %s\n", error.what());
    return 1;
}
