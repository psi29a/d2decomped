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
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string_view>
#include <utility>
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

// The gear auras' and the merc's item states' checks in turn (FUN_005bf510, FUN_005c9480).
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

    // The merc's mana (stat 8): FUN_00572840 gives it no max mana, so its gear's maxmana alone holds any; its own mana
    // leech fills it (FUN_0057aa00, capped), a monster's mana drain takes it (FUN_0057aa60 in FUN_0057c6c0).
    auto merc_mana_gear = actor.character.items[std::size_t(weapon)];
    actor.character.merc_items = { merc_mana_gear };
    actor.gear_auras.clear();
    actor.gear_aura_events.clear();
    actor.gear_aura_sources.clear();
    assert(fight.merc_max_mana() == 0);
    fight.merc_mana_back(10 << 8);
    assert(actor.merc_mana == 0);
    merc_mana_gear.props.push_back({ .stat = d2d::d2s::kMaxMana, .param = 0, .value = 30 });
    actor.character.merc_items = { merc_mana_gear };
    assert(fight.merc_max_mana() == 30 << 8);
    fight.merc_mana_back(10 << 8);
    assert(actor.merc_mana == 10 << 8);
    fight.merc_mana_back(40 << 8);
    assert(actor.merc_mana == 30 << 8);
    d2d::rules::StruckBlow drain;
    drain.mana_drain_fine = 12 << 8;
    fight.unit_drain_heal(drain, 100 << 8, &actor.merc_mana);
    assert(actor.merc_mana == 18 << 8);
    drain.mana_drain_fine = 18 << 8;
    fight.unit_drain_heal(drain, 100 << 8, &actor.merc_mana);
    assert(actor.merc_mana == 0);
    std::printf("OK: the merc's mana fills from its leech up to its gear's max, a drain takes it\n");

    // Its gear's Fanaticism (FUN_005cf010): passivestat1 (damagepercent, ln56) over the party's aurastat on its own
    // list only while its mana is over the cost (0): with none, the party's share.
    const int fanaticism = data->skills.by_name.at("Fanaticism");
    const auto* fanatic = data->skills.get(fanaticism);
    assert(fanatic->immediate && fanatic->passive_state.empty());
    const auto damage_percent = std::size_t(fanatic->passive_stat[0]);
    auto merc_fanatic = merc_mana_gear;
    merc_fanatic.props.push_back({ .stat = d2d::rules::kStatItemAura, .param = fanaticism, .value = 10 });
    actor.character.merc_items = { merc_fanatic };
    fight.aura_pulse(400 * 40);
    assert(actor.gear_auras.size() == 1 && actor.gear_auras[0].merc && actor.gear_auras[0].on());
    const auto merc_damage_percent = [&] {
        d2d::rules::StatSum sum{};
        fight.merc_state_stats(sum);
        return sum[damage_percent];
    };
    const auto party = merc_damage_percent();
    actor.merc_mana = 1;
    const auto own = merc_damage_percent();
    assert(party > 0 && own == 50 + 17 * 9 && own > party);
    actor.merc_mana = 0;
    std::printf("OK: the merc's gear Fanaticism gives it its own share with mana, the party's without\n");

    // Its own Hireling.txt Holy Freeze (its AI's, do 81: FUN_005d0920) puts its passivestats (coldmindam,
    // coldmaxdam) on it as the gear's do; mana >= cost (0) passes at none.
    const int holy_freeze = data->skills.by_name.at("Holy Freeze");
    const auto cold_min = std::size_t(data->skills.get(holy_freeze)->passive_stat[0]);
    actor.character.merc_items = { merc_mana_gear };
    fight.aura_pulse(410 * 40);
    actor.merc_ids = {};
    actor.merc_levels = {};
    actor.merc_ids[0] = holy_freeze;
    actor.merc_levels[0] = 6;
    {
        d2d::rules::StatSum sum{};
        fight.merc_state_stats(sum);
        assert(sum[cold_min] == 0);
        actor.merc_aura = holy_freeze;
        sum = {};
        fight.merc_state_stats(sum);
        assert(sum[cold_min] > 0);
        actor.merc_aura = -1;
    }
    std::printf("OK: the merc's own Holy Freeze adds its cold to the merc as it runs\n");

    // Its gear's Redemption (Phoenix): the merc's pulse redeems a corpse in reach on the merc's seed, its life and
    // mana up (FUN_005d0d70), the mana at most its gear's max.
    {
        const auto* redemption = data->skills.get(data->skills.by_name.at("Redemption"));
        fight.monsters.clear();
        fight.monsters.push_back(make_monster(*data, int(zombie), actor.merc->unit.x + 1, actor.merc->unit.y, make_rng, 0));
        auto& corpse = fight.monsters.back();
        corpse.hit_points = 0;
        corpse.mode = "DD";
        actor.merc->hit_points = 10;
        actor.merc_mana = 0;
        const int player_mana = int(actor.character.stats.values[d2d::d2s::kMana]);
        for (int pulse = 0; pulse < 50 && !corpse.corpse_used; ++pulse) fight.redemption_pulse(*redemption, 10, true, 1000);
        assert(corpse.corpse_used);
        assert(actor.merc->hit_points > 10 && actor.merc_mana == 30 << 8 && actor.character.stats.values[d2d::d2s::kMana] == player_mana);
    }
    std::printf("OK: the merc's gear Redemption redeems a corpse for the merc's life and mana\n");

    // An item's self state cast by the merc (FUN_005c9480, do 18; Blaze's do 23): its aurastats on the merc (Venom's
    // poison on its blows) for auralen frames; Blaze's fire where it walks into a new subtile (FUN_005c9d90);
    // Chilling Armor's too (its bolt: test_merc_armors).
    {
        const auto* venom = data->skills.get(data->skills.by_name.at("Venom"));
        const auto poison_min = std::size_t(venom->aurastat[0]);
        actor.merc->hit_points = 100;
        actor.merc->mode = "NU";
        d2d::rules::StatSum before{};
        fight.merc_state_stats(before);
        assert(fight.item_cast({ .skill = venom->id, .level = 5, .merc = true }, 500 * 40));
        d2d::rules::StatSum after{};
        fight.merc_state_stats(after);
        assert(after[poison_min] > before[poison_min] && actor.merc_self_states.size() == 1);
        assert(actor.merc_self_states[0].until > 500 * 40);
        // Its blows' poison runs over Venom's stat 101 (FUN_0057b7d0 reads it before stat 59), its missiles' too
        // (FUN_0064a930): with no poison-length gear the poison isn't lost.
        const auto venomous = fight.merc_fighter();
        const auto length = after[d2d::d2s::kPoisonOverrideLength];
        assert(length > 0 && venomous.poison_len == length && venomous.record_poison_len == length && venomous.elem[3].second > 0);
        const int chilling = data->skills.by_name.at("Chilling Armor");
        const bool chilled = fight.item_cast({ .skill = chilling, .level = 5, .merc = true }, 500 * 40);
        assert(chilled && actor.merc_self_states.size() == 2);

        const auto* blaze = data->skills.get(data->skills.by_name.at("Blaze"));
        assert(fight.item_cast({ .skill = blaze->id, .level = 5, .merc = true }, 500 * 40) && actor.merc_self_states.size() == 3);
        fight.pending.clear();
        fight.merc_blaze(501 * 40);                                  // standing: no fire
        actor.merc->unit.walking = true;
        fight.merc_blaze(502 * 40);                                  // walking, the same subtile: none
        assert(fight.pending.empty());
        actor.merc->unit.x = actor.merc->unit.x + 0.4f;
        fight.merc_blaze(503 * 40);
        assert(fight.pending.size() == 1 && fight.pending[0].by_merc && fight.pending[0].skill == blaze->id);
        actor.merc->unit.walking = false;
        fight.pending.clear();
    }
    // One armor at a time (FUN_0056c740's group), its own Frozen Armor or an item's Chilling Armor, in either order.
    {
        const int frozen = data->skills.by_name.at("Frozen Armor"), chilling = data->skills.by_name.at("Chilling Armor");
        const std::uint32_t now = 510 * 40;
        actor.merc_self_states.clear();
        actor.merc_buff = { frozen, 5, ~0u };
        const bool chilled = fight.item_cast({ .skill = chilling, .level = 5, .merc = true }, now);
        assert(chilled && actor.merc_self_states.size() == 1 && actor.merc_buff.skill == -1);

        const auto* npc_before = std::exchange(actor.merc_npc, &data->mon_npc[std::size_t(data->monsters.by_id.at("act2hire"))]);
        if (fight.monsters.empty()) fight.monsters.emplace_back(*actor.merc);
        actor.merc_target = 0;
        actor.merc_skill = frozen;
        actor.merc_skill_level = 5;
        actor.merc->mode = "SC";
        actor.merc->struck = false;
        actor.merc->scheduled_action_ms = now;
        actor.merc->mode_until = now + 1000;
        fight.merc_turn(now, 0.04f, Crowd{}, false);
        assert(actor.merc_buff.skill == frozen && actor.merc_self_states.empty());
        actor.merc_buff = {};
        actor.merc_skill = -1;
        actor.merc_npc = npc_before;
        actor.merc->mode = "NU";
    }
    std::printf("OK: the merc's own Frozen Armor and an item's Chilling Armor replace each other\n");
    std::printf("OK: an item's Venom and Blaze on the merc: its poison, its fire trail; Chilling Armor taken\n");

    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_gear_auras: %s\n", error.what());
    return 1;
}
