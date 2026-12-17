// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The gear's auras (item_aura, stat 151: Last Wish's Might, Dragon's Holy
// Fire, Insight's Meditation), with the game's MPQs (D2_MPQ_DIR; the 1.14d
// ones with D2_PATCH_INSTALLER): FUN_0055b800 case 0x97 -> FUN_005bf510 arms
// unit event 9, casting at once for an `immediate` row; FUN_0056fe40 pulses
// at the stat's level while its holder lives, the merc's too.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <item_events.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string_view>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

// The character's worn weapon (the new character's, right arm), -1 none.
int worn_weapon(const std::vector<d2d::d2s::Item>& items) {
    for (std::size_t index = 0; index < items.size(); ++index)
        if (items[index].location == d2d::d2s::item_location::kEquipped && items[index].slot == d2d::d2s::body_location::kRightArm) return int(index);
    return -1;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && data->town.id == 1);
    if (!data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng rng(7);
    constexpr int kBarbarian = 4;
    auto made = new_character(*data, kBarbarian, "Headless", false, true, rng);
    Character character;
    character.character_class = kBarbarian;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    actor.aura = -1;
    const int weapon = worn_weapon(actor.character.items);
    assert(weapon >= 0);

    const int might = data->skills.by_name.at("Might"), holy_fire = data->skills.by_name.at("Holy Fire"), meditation = data->skills.by_name.at("Meditation");
    assert(data->skills.get(might)->immediate && !data->skills.get(holy_fire)->immediate);

    // Might (immediate) on the weapon: on from the frame it's worn, at the stat's level, the player's own, its look.
    actor.character.items[std::size_t(weapon)].props.push_back({ .stat = d2d::rules::kStatItemAura, .param = might, .value = 17 });
    assert(fight.friendly_auras(actor.player.x, actor.player.y).empty());
    fight.aura_pulse(1000);                                  // frame 25
    assert(actor.gear_auras.size() == 1 && actor.gear_auras[0].skill == might && actor.gear_auras[0].level == 17);
    assert(actor.gear_auras[0].next == 51 * 40);             // FUN_0056cd50: the next frame 1 past a multiple of perdelay 50
    {
        const auto covering = fight.friendly_auras(actor.player.x, actor.player.y);
        assert(covering.size() == 1 && covering[0].skill->id == might && covering[0].level == 17 && covering[0].by_hero);
        const auto looks = fight.aura_states_on(actor.player.x, actor.player.y, actor.aura);
        assert(std::ranges::contains(looks, std::string_view("might")));
    }
    // The clock runs on while it's worn at that level; a second Might item sums into one aura and arms it again.
    fight.aura_pulse(51 * 40);
    assert(actor.gear_auras[0].next == 101 * 40);
    actor.character.items[std::size_t(weapon)].props.push_back({ .stat = d2d::rules::kStatItemAura, .param = might, .value = 3 });
    fight.aura_pulse(60 * 40);
    assert(actor.gear_auras.size() == 1 && actor.gear_auras[0].level == 20 && actor.gear_auras[0].next == 101 * 40);
    std::printf("OK: a gear's Might is on as it's worn, at the stat's level, on its own clock\n");

    // Dead (mode DT): its pulse drops the event and the aura goes; living again, it's armed anew.
    actor.pmode = kModeDT;
    fight.aura_pulse(101 * 40);
    assert(actor.gear_auras[0].next == Fight::Hero::GearAura::kDropped && fight.friendly_auras(actor.player.x, actor.player.y).empty());
    fight.aura_pulse(110 * 40);
    assert(actor.gear_auras[0].next == Fight::Hero::GearAura::kDropped);
    actor.pmode = kModeNU;
    fight.aura_pulse(120 * 40);
    assert(actor.gear_auras[0].next == 151 * 40 && fight.friendly_auras(actor.player.x, actor.player.y).size() == 1);
    // Taken off: gone.
    std::erase_if(actor.character.items[std::size_t(weapon)].props, [](const d2d::d2s::ItemProp& prop) { return prop.stat == d2d::rules::kStatItemAura; });
    fight.aura_pulse(130 * 40);
    assert(actor.gear_auras.empty() && fight.friendly_auras(actor.player.x, actor.player.y).empty());
    std::printf("OK: it stops while its holder is dead and when it's taken off\n");

    // Holy Fire (not immediate) out of town: no cast as it's worn, its fire at a zombie on its first pulse, the
    // holyfire look on the player and the monster shown in it.
    const Level* moor = data->level(d2d::rules::level_ids::kBloodMoor);
    assert(moor);
    world.level = moor;
    fight.enter(moor);
    const auto zombie = data->monsters.by_id.at("zombie1");
    d2d::rules::Rng make_rng{ 3 };
    fight.monsters.push_back(make_monster(*data, int(zombie), actor.player.x + 1, actor.player.y, make_rng, 0));
    auto& burnt = fight.monsters.back();
    burnt.hit_points = burnt.stats.hit_points = 100000;
    actor.character.items[std::size_t(weapon)].props.push_back({ .stat = d2d::rules::kStatItemAura, .param = holy_fire, .value = 14 });
    fight.aura_pulse(140 * 40);
    assert(actor.gear_auras.size() == 1 && actor.gear_auras[0].next == 151 * 40 && burnt.hit_points == 100000);
    // Not cast yet (FUN_005bf510 casts only an `immediate` row): no state on the zombie, no look, till its pulse.
    assert(!fight.in_aura(burnt) && fight.gear_aura_states(actor, false).empty());
    fight.aura_pulse(151 * 40);
    assert(burnt.hit_points < 100000 && actor.gear_auras[0].next == 201 * 40);
    assert(fight.in_aura(burnt));
    const auto states = fight.gear_aura_states(actor, false);
    assert(states.size() == 1 && states[0] == "holyfire");
    std::printf("OK: a gear's Holy Fire burns and shows from its first pulse, not as it's worn\n");
    std::erase_if(actor.character.items[std::size_t(weapon)].props, [](const d2d::d2s::ItemProp& prop) { return prop.stat == d2d::rules::kStatItemAura; });
    fight.monsters.clear();

    // The merc's (Insight's Meditation): from the merc, at its level, over the player beside it; none while it's dead.
    Monster merc;
    merc.hit_points = 10;
    merc.unit.x = actor.player.x + 1; merc.unit.y = actor.player.y;
    actor.merc = merc;
    actor.merc_st.level = 20;
    auto merc_weapon = actor.character.items[std::size_t(weapon)];
    merc_weapon.props.push_back({ .stat = d2d::rules::kStatItemAura, .param = meditation, .value = 12 });
    actor.character.merc_items = { merc_weapon };
    fight.aura_pulse(160 * 40);
    assert(actor.gear_auras.size() == 1 && actor.gear_auras[0].merc && actor.gear_auras[0].next == 201 * 40);
    assert(fight.friendly_auras(actor.player.x, actor.player.y).empty());   // not immediate: from its first pulse
    fight.aura_pulse(201 * 40);
    {
        const auto covering = fight.friendly_auras(actor.player.x, actor.player.y);
        assert(covering.size() == 1 && covering[0].skill->id == meditation && covering[0].level == 12 && !covering[0].by_hero);
    }
    actor.merc->unit.x = actor.player.x + 40;
    assert(fight.friendly_auras(actor.player.x, actor.player.y).empty());
    actor.merc->unit.x = actor.player.x + 1;
    actor.merc->hit_points = 0;
    actor.merc->mode = "DT";
    fight.aura_pulse(251 * 40);
    assert(actor.gear_auras[0].next == Fight::Hero::GearAura::kDropped && fight.friendly_auras(actor.player.x, actor.player.y).empty());
    std::printf("OK: the merc's gear's Meditation from the merc, none while it's dead\n");

    // A kill by the merc's gear's Holy Fire is the merc's (FUN_0057c6c0's event 9 on the striker): its gear's heal
    // after kill (stat 86) tops up its life, not the player's, though the player's gear has it too.
    actor.merc->hit_points = 10;
    actor.merc->mode = "NU";
    actor.merc_st.life = 200;
    auto merc_fire = actor.character.items[std::size_t(weapon)];
    merc_fire.props.push_back({ .stat = d2d::rules::kStatItemAura, .param = holy_fire, .value = 14 });
    merc_fire.props.push_back({ .stat = d2d::rules::kStatHealAfterKill, .param = 0, .value = 5 });
    actor.character.merc_items = { merc_fire };
    actor.character.items[std::size_t(weapon)].props.push_back({ .stat = d2d::rules::kStatHealAfterKill, .param = 0, .value = 5 });
    auto& player_life = actor.character.stats.values[d2d::d2s::kLife];
    player_life = actor.character.stats.values[d2d::d2s::kMaxLife] / 2;
    const auto player_before = player_life;
    fight.monsters.push_back(make_monster(*data, int(zombie), actor.merc->unit.x + 1, actor.merc->unit.y, make_rng, 0));
    fight.monsters.back().hit_points = fight.monsters.back().stats.hit_points = 1;
    fight.aura_pulse(260 * 40);
    assert(actor.gear_auras.size() == 1 && actor.gear_auras[0].merc && actor.gear_auras[0].next == 301 * 40);
    fight.aura_pulse(301 * 40);
    assert(!fight.monsters.back().alive());
    assert(actor.merc->hit_points == 15 && player_life == player_before);
    std::printf("OK: the merc's gear aura's kill heals the merc after the kill, not the player\n");

    // Its Holy Fire's passivestats (firemindam / firemaxdam: FUN_005cf3a0 onto the caster's list) go on the merc's
    // own blows, once cast; none on the player's.
    const auto elem_max = [](const d2d::rules::Fighter& fighter) {
        int total = 0;
        for (const auto& range : fighter.elem_stats) total += range.second;
        return total;
    };
    assert(elem_max(fight.merc_fighter()) > 0);
    actor.gear_auras[0].cast = false;
    assert(elem_max(fight.merc_fighter()) == 0);
    std::printf("OK: the merc's gear Holy Fire adds its fire to the merc's blows\n");

    // One event an item (FUN_005bf510 keys it by the item whose list changed the stat): a second item with the same
    // aura arms a second pulse at the summed level; one taken off while the other keeps the sum up re-arms its own,
    // and both keep pulsing; a level gained (FUN_0055f500) re-arms each item's.
    for (auto& item : actor.character.items) std::erase_if(item.props, [](const d2d::d2s::ItemProp& prop) { return prop.stat == d2d::rules::kStatItemAura; });
    for (auto& item : actor.character.merc_items) std::erase_if(item.props, [](const d2d::d2s::ItemProp& prop) { return prop.stat == d2d::rules::kStatItemAura; });
    fight.aura_pulse(400 * 40);
    assert(actor.gear_auras.empty() && actor.gear_aura_events.empty());
    int other = -1;
    for (std::size_t index = 0; index < actor.character.items.size(); ++index)
        if (int(index) != weapon && actor.character.items[index].location == d2d::d2s::item_location::kEquipped) other = int(index);
    assert(other >= 0);
    auto& first = actor.character.items[std::size_t(weapon)];
    auto& second = actor.character.items[std::size_t(other)];
    first.id = 501;
    second.id = 502;
    const auto& meditation_row = *data->skills.get(meditation);
    first.props.push_back({ .stat = d2d::rules::kStatItemAura, .param = meditation, .value = 5 });
    fight.aura_pulse(410 * 40);
    second.props.push_back({ .stat = d2d::rules::kStatItemAura, .param = meditation, .value = 4 });
    fight.aura_pulse(420 * 40);
    const auto event_of = [&](int item) {
        const auto found = std::ranges::find(actor.gear_aura_events, item, &Fight::Hero::GearAuraEvent::item);
        assert(found != actor.gear_aura_events.end());
        return found->next;
    };
    assert(actor.gear_auras.size() == 1 && actor.gear_auras[0].level == 9 && actor.gear_aura_events.size() == 2);
    assert(event_of(501) == fight.aura_due(meditation_row, 5, 410 * 40) && event_of(502) == fight.aura_due(meditation_row, 9, 420 * 40));
    std::erase_if(first.props, [](const d2d::d2s::ItemProp& prop) { return prop.stat == d2d::rules::kStatItemAura; });
    fight.aura_pulse(430 * 40);
    assert(actor.gear_auras.size() == 1 && actor.gear_auras[0].level == 4 && actor.gear_aura_events.size() == 2);
    assert(event_of(501) == fight.aura_due(meditation_row, 4, 430 * 40));
    fight.gear_auras_relinked(440 * 40);
    assert(event_of(502) == fight.aura_due(meditation_row, 4, 440 * 40));
    std::printf("OK: an event an item: two items pulse twice, one taken off still pulses, a level re-arms them\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_gear_auras: %s\n", error.what());
    return 1;
}
