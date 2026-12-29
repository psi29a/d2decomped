// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A Shadow's MonEquip gear through the real Fight::cast_summon and its action
// frame's Fight::summon (do 49, FUN_005d6e70 -> FUN_005d6b60 at 0x5d6fcd):
// made at its skill's Param1 + (level - 1) x Param2, 99 at most
// (rules::shadow_gear_level), its rows from the skill level down. The
// Warrior's claws (ces, btl: quality 4), and a "    " slot (torso, head) made
// new from the code of the owner's item there, none where the owner wears
// nothing. Its weapons' speeds then rate its attacks (made_attack_rate: slot
// 4's, with slot 5's averaged in, rules::dual_wield_rate), and
// its blow is its own unit's (FUN_0057b7d0, Fight::shadow_gear_fighter): the
// right hand's claw with the other's list off (FUN_00623c80), not its owner's.
// A missile's pierce is its owner unit's (FUN_005ad730 -> FUN_0057be00):
// a Shadow's gear, nothing on another pet's shot, the player's on its own.
// Its passive skills (FUN_00647280 -> FUN_00646d60) count in its blow.
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <mon_equip.hpp>
#include <rules.hpp>
#include <shadows.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct Summoned {
    Fight::Pet pet;
    d2d::rules::Fighter swing, kick, owner;
    std::array<int, 4> shadow_pierce{}, pet_pierce{}, player_pierce{}, gone_pierce{};
    d2d::rules::Fighter without_mastery, with_mastery, gone_owner;
};

// An Assassin in quilted armour on an open Blood Moor; the Shadow of `skill_name` summoned at `lvl`.
Summoned summon(const GameData& data, std::string_view skill_name, int lvl, bool ring) {
    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(data, d2d::d2s::kAssassin, "Headless", false, true, rng);
    character.name = "Headless";
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    std::erase_if(character.items, [](const d2d::d2s::Item& item) {
        return item.location == d2d::d2s::item_location::kEquipped && (item.slot == d2d::d2s::body_location::kTorso || item.slot == d2d::d2s::body_location::kHead);
    });
    auto& armour = character.items.emplace_back();
    armour.code = "qui";
    armour.id = 9000;
    armour.location = d2d::d2s::item_location::kEquipped;
    armour.slot = d2d::d2s::body_location::kTorso;
    armour.defense = 10;
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    character.stats.values[d2d::d2s::kLevel] = 40;
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    Level open = *data.level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world->level = &open;
    world->fight.enter(&open);
    world->fight.skill_level = [lvl](int) { return lvl; };
    world->fight.skill_base = world->fight.skill_level;
    const int skill = data.skills.by_name.at(std::string(skill_name));
    auto* actor = world->actor;
    actor->character.stats.values[d2d::d2s::kMana] = 500 << 8;
    actor->pmode = -1;
    const bool cast = world->fight.cast_summon(skill, actor->player.x + 3, actor->player.y, 100000);
    if (cast) world->fight.summon(*data.skills.get(skill), 100000);   // its action frame's (strike.cpp)
    assert(cast && actor->pets.size() == 1 && actor->pets.front().mirror);
    // A missile's pierce is its owner unit's (FUN_005ad730 -> FUN_0057be00): the player's fire pierce reaches
    // its own shot only; the Shadow's, its gear's (a cold-pierce item on it); another pet's shot (Missile::pet) none.
    actor->psum[d2d::d2s::kPassiveFirePierce] = 25;
    auto& pet = actor->pets.front();
    if (ring) pet.gear.push_back({ .code = "rin", .location = d2d::d2s::item_location::kEquipped, .slot = d2d::d2s::body_location::kRightRing,
                         .props = { { d2d::d2s::kPassiveColdPierce, 0, 15 } } });
    Missile by_shadow, by_pet, by_player, by_gone;
    by_shadow.striker = pet.monster.id;
    by_shadow.friendly = by_pet.friendly = by_player.friendly = by_gone.friendly = true;
    by_pet.pet = pet.monster.id + 1000;
    by_gone.striker = pet.monster.id + 2000;                                             // a Shadow gone since it shot
    Fight::Pet hydra;
    hydra.monster.id = by_pet.pet;
    actor->pets.push_back(std::move(hydra));
    const auto& shadow = actor->pets.front();
    // Its own passives (FUN_00647280 -> FUN_00646d60): Claw Mastery on its list or not.
    const int claw_mastery = data.skills.by_name.at("Claw Mastery");
    auto bare = shadow;
    std::erase_if(bare.skill_list, [&](const d2d::rules::ShadowListed& listed) { return listed.id == claw_mastery; });
    auto master = bare;
    master.skill_list.push_back({ .id = claw_mastery, .level = 10 });
    return { shadow, world->fight.shadow_gear_fighter(shadow, false), world->fight.shadow_gear_fighter(shadow, true), actor->player_combat,
             world->fight.missile_pierce(by_shadow), world->fight.missile_pierce(by_pet), world->fight.missile_pierce(by_player),
             world->fight.missile_pierce(by_gone),
             world->fight.shadow_gear_fighter(bare, false), world->fight.shadow_gear_fighter(master, false),
             world->fight.missile_owner_fighter(by_gone) };
}

const d2d::d2s::Item* in_slot(const Fight::Pet& pet, int slot) {
    const auto found = std::ranges::find(pet.gear, slot, &d2d::d2s::Item::slot);
    return found == pet.gear.end() ? nullptr : &*found;
}

}   // namespace

int main() try {
    // FUN_004efcb0's Param1 + (level - 1) x Param2, 1 at least, the max level at most.
    assert(d2d::rules::shadow_gear_level(15, 40, 1, 99) == 15);
    assert(d2d::rules::shadow_gear_level(15, 40, 2, 99) == 55);
    assert(d2d::rules::shadow_gear_level(15, 40, 3, 99) == 95);
    assert(d2d::rules::shadow_gear_level(15, 40, 4, 99) == 99);
    assert(d2d::rules::shadow_gear_level(15, 40, 0, 99) == 1);
    assert(d2d::rules::shadow_gear_level(-5, 0, 1, 99) == 1);
    // FUN_00623f50 0x624285..0x62428c: (a + b) / 2 toward 0 (cdq; sub; sar), less a.
    assert(d2d::rules::dual_wield_rate(-10, -15) == -2);        // -25 / 2 = -12, + 10
    assert(d2d::rules::dual_wield_rate(0, -15) == -7);
    assert(d2d::rules::dual_wield_rate(-20, 10) == 15);         // -10 / 2 = -5, + 20
    assert(d2d::rules::dual_wield_rate(-15, -15) == 0);

    namespace fs = std::filesystem;
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: needs D2_MPQ_DIR with d2data.mpq"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(fs::path(mpq_dir), patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }

    const auto summoned = summon(*data, "Shadow Warrior", 1, true);
    const auto& warrior = summoned.pet;
    const auto* right = in_slot(warrior, d2d::d2s::body_location::kRightArm);
    const auto* left = in_slot(warrior, d2d::d2s::body_location::kLeftArm);
    const auto* torso = in_slot(warrior, d2d::d2s::body_location::kTorso);
    assert(right && right->code == "ces" && right->quality == 4 && right->ilvl == 15);
    assert(left && left->code == "btl" && left->quality == 4);
    assert(torso && torso->code == "qui" && torso->quality == 4 && torso->id != 9000);   // made new, not the owner's
    assert(!in_slot(warrior, d2d::d2s::body_location::kHead));                          // the owner wears no helm
    assert(warrior.gear.size() == 4);                                                    // and the test's ring (below)
    assert((summoned.shadow_pierce == std::array<int, 4>{ 0, 0, 15, 0 }));
    assert((summoned.pet_pierce == std::array<int, 4>{}));
    assert((summoned.player_pierce == std::array<int, 4>{ 25, 0, 0, 0 }));
    assert((summoned.gone_pierce == std::array<int, 4>{}));                              // its owner gone: none, not the player's
    assert(summoned.gone_owner.phys_lo == 0 && summoned.gone_owner.phys_hi == 0 && summoned.gone_owner.attack_rating == 0);
    // Claw Mastery's passives on a claw in hand: its to-hit share and more; none without it.
    assert(summoned.without_mastery.mastery_tohit == 0);
    assert(summoned.with_mastery.mastery_tohit > 0 && summoned.with_mastery.ar_pct > summoned.without_mastery.ar_pct);
    const int cestus_speed = data->rules.item_base.at("ces").speed, talons_speed = data->rules.item_base.at("btl").speed;
    assert(warrior.made_attack_rate == -cestus_speed + d2d::rules::dual_wield_rate(-cestus_speed, -talons_speed));

    // Its swing: the Cestus's damage (its own enhanced damage on it), not the owner's katar; its to-hit its own
    // (MonStats A1TH, its skill's aurastat, the swinging claw's) and no dexterity.
    const auto& cestus = data->rules.item_base.at("ces");
    const auto& swing = summoned.swing;
    assert(swing.min >= cestus.mindam && swing.max >= cestus.maxdam && swing.max <= cestus.maxdam * 4);
    assert(swing.ar_base > 0 && swing.ar_base != summoned.owner.ar_base);
    std::int64_t talons_to_hit = 0;
    for (const auto& prop : left->props) if (prop.stat == d2d::d2s::kToHit) talons_to_hit += prop.value;
    assert(swing.ar_base == warrior.to_hit_unscaled - talons_to_hit);
    // Its kick: no weapon in it.
    assert(summoned.kick.max < cestus.mindam || summoned.kick.max <= 2);

    // The Master at level 12: the level-11 rows and those below fill each slot from the highest row down.
    const auto master = summon(*data, "Shadow Master", 12, false).pet;
    const auto* neck = in_slot(master, d2d::d2s::body_location::kNeck);
    const auto* gloves = in_slot(master, d2d::d2s::body_location::kGloves);
    assert(!neck);                                                                       // the level-17 amulet's row is skipped
    assert(gloves && gloves->quality == 6 && gloves->ilvl == 99);                       // the level-11 row's rare gloves
    for (const auto& item : master.gear) assert(item.ilvl == 99);

    // FUN_005d6cf0: at skill level 1 neither its skill's stats (resists, defense, to-hit), its sumumod nor more life;
    // from level 2 all three, Param1 % of its rolled life for each level past the first.
    const auto first = summon(*data, "Shadow Master", 1, false).pet;
    const auto umod = data->skills.get(master.skill)->sumumod;
    const auto has_umod = [umod](const Fight::Pet& pet) { return std::ranges::find(pet.monster.mods, umod) != pet.monster.mods.end(); };
    assert(!has_umod(first) && has_umod(master));
    const auto& life = data->monsters.types.at(std::size_t(master.monster.type)).diff[0];
    assert(life.min_hp == life.max_hp && first.monster.stats.hit_points == life.min_hp);
    const int raised = life.min_hp * (100 + 11 * data->skills.get(master.skill)->par[0]);
    assert(master.monster.stats.hit_points == (raised + 99) / 100);                     // this seed's gear has no life on it
    for (std::size_t element = 0; element < first.res.size(); ++element) assert(first.res[element] < master.res[element]);
    std::printf("OK: a Shadow wears its MonEquip gear (warrior %zu items, master %zu)\n", warrior.gear.size(), master.gear.size());
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
