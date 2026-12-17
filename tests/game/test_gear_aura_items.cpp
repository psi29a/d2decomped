// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A gear aura's event 9 is the item's (FUN_005bf510 keyed by the owner of the
// list that changed the stat, docs/research/re/skills.md "The gear's auras"):
// two items with one aura pulse twice at the summed level, one taken off while
// the other keeps the sum up goes on, a level's relink re-arms each but not one
// taken off since the last tick. A hook's key taken off and put back between
// ticks is filed newest (Fight::gear_worn after each move). Made-up data
// (test_data.hpp): the rule, not the game's numbers.
#include <character.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <item_events.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

int main() try {
    using d2d::game::Fight;
    constexpr int kMeditation = 120;
    d2d::test::TestData test;
    auto& row = test.skill(kMeditation, "Meditation");
    row.aura = true;
    row.aurastate = "meditation";
    test.state("meditation");

    d2d::game::Character character;
    character.character_class = d2d::d2s::kPaladin;
    character.name = "Paladin";
    character.stats.values[d2d::d2s::kLevel] = 30;
    character.stats.values[d2d::d2s::kMaxLife] = 500 << 8;
    character.stats.values[d2d::d2s::kLife] = 500 << 8;
    for (const int slot : { d2d::d2s::body_location::kRightArm, d2d::d2s::body_location::kLeftArm }) {
        auto& item = character.items.emplace_back();
        item.code = "test";
        item.location = d2d::d2s::item_location::kEquipped;
        item.slot = slot;
    }
    d2d::game::World world(&test.data, -1, -1);
    world.enter(character);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    auto& first = actor.character.items[0];
    auto& second = actor.character.items[1];
    first.flags = second.flags = 0;                         // the requirements pass flags an item with no Items.txt row (0x4000)
    const auto event_of = [&](int item) {
        const auto found = std::ranges::find(actor.gear_aura_events, item, &Fight::Hero::GearAuraEvent::item);
        assert(found != actor.gear_aura_events.end());
        return found->next;
    };
    const auto& meditation = *test.data.skills.get(kMeditation);

    first.props.push_back({ .stat = d2d::rules::kStatItemAura, .param = kMeditation, .value = 5 });
    fight.gear_auras_worn(410 * 40);
    second.props.push_back({ .stat = d2d::rules::kStatItemAura, .param = kMeditation, .value = 4 });
    fight.gear_auras_worn(420 * 40);
    const bool two = actor.gear_auras.size() == 1 && actor.gear_auras[0].level == 9 && actor.gear_aura_events.size() == 2;
    assert(two);
    const auto first_due = event_of(first.id), second_due = event_of(second.id);
    assert(first_due == fight.aura_due(meditation, 5, 410 * 40) && second_due == fight.aura_due(meditation, 9, 420 * 40));

    std::erase_if(first.props, [](const d2d::d2s::ItemProp& prop) { return prop.stat == d2d::rules::kStatItemAura; });
    fight.gear_auras_worn(430 * 40);
    const bool kept = actor.gear_auras.size() == 1 && actor.gear_auras[0].level == 4 && actor.gear_aura_events.size() == 2;
    assert(kept);
    const auto rearmed = event_of(first.id);
    assert(rearmed == fight.aura_due(meditation, 4, 430 * 40));

    fight.gear_auras_relinked(440 * 40);
    const auto relinked = event_of(second.id);
    assert(relinked == fight.aura_due(meditation, 4, 440 * 40));

    std::erase_if(second.props, [](const d2d::d2s::ItemProp& prop) { return prop.stat == d2d::rules::kStatItemAura; });
    fight.gear_auras_worn(450 * 40);
    const bool off = actor.gear_auras.empty() && actor.gear_aura_events.empty();
    assert(off);

    second.props.push_back({ .stat = d2d::rules::kStatItemAura, .param = kMeditation, .value = 3 });
    fight.gear_auras_worn(460 * 40);
    std::erase_if(second.props, [](const d2d::d2s::ItemProp& prop) { return prop.stat == d2d::rules::kStatItemAura; });
    const auto before = actor.character.stats;
    fight.levelled_up(before, 470 * 40);
    const bool not_back = actor.gear_auras.empty() && actor.gear_aura_events.empty();
    assert(not_back);

    constexpr int kHit = d2d::rules::kStatSkillOnHit;
    constexpr int kFirstKey = 3 * 64 + 1, kSecondKey = 5 * 64 + 1;
    const std::array hit{ kHit };
    first.props.push_back({ .stat = kHit, .param = kFirstKey, .value = 10 });
    second.props.push_back({ .stat = kHit, .param = kSecondKey, .value = 10 });
    fight.gear_worn(480 * 40);
    const auto filed = fight.worn_hooks(false, hit);
    assert((filed == std::vector<d2d::rules::ItemHook>{ { kHit, kSecondKey, 10 }, { kHit, kFirstKey, 10 } }));
    auto taken = std::move(first.props);
    first.props.clear();
    fight.gear_worn(480 * 40);
    first.props = std::move(taken);
    fight.gear_worn(480 * 40);
    const auto refiled = fight.worn_hooks(false, hit);
    assert((refiled == std::vector<d2d::rules::ItemHook>{ { kHit, kFirstKey, 10 }, { kHit, kSecondKey, 10 } }));
    std::printf("OK: an event an item: two items pulse twice, one taken off still pulses, a level re-arms the worn ones, 0 ends it; a hook off and on is newest\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_gear_aura_items: %s\n", error.what());
    return 1;
}
