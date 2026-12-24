// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Casts at a unit of one's own side. Unsummon (0x56cba0, 0x56cc20) takes the caster's pet whose PetType row has
// unsummon, and nothing else starts it. Enchant (FUN_005ca030) goes on the caster's merc or pet, or a party member
// (FUN_00554de0), with the caster's length and stats; anyone else leaves it on the caster. Needs the game data.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <optional>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: 1.14d's tables: set D2_PATCH_INSTALLER\n"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng rng(7);
    constexpr int kSorceress = 1;
    auto made = new_character(*data, kSorceress, "Headless", false, true, rng);
    Character character;
    character.character_class = kSorceress;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = std::move(made.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    auto& caster = *world.actor;
    auto& partner = world.add_player();
    world.act_as(caster);
    auto& fight = world.fight;
    fight.skill_level = [](int) { return 5; };

    std::uint32_t now = 1000;
    const auto cast_at = [&](int skill, int unit, int unit_type) {
        caster.character.stats.values[d2d::d2s::kMana] = 200 << 8;
        caster.skill_delay = 0;
        const bool started = fight.cast(skill, now, std::nullopt, unit, unit_type);
        for (const auto end = now + 4000; caster.pmode >= 0 && now < end; now += kTickMs) fight.player_modes(false, now, float(kTickMs) / 1000.f);
        assert(caster.pmode < 0);
        return started;
    };
    const auto pet_of = [&](const char* skill_name, int id) -> Fight::Pet& {
        auto& pet = caster.pets.emplace_back();
        pet.skill = data->skills.by_name.at(skill_name);
        pet.where = fight.level;
        pet.monster.id = id;
        pet.monster.type = 0;
        pet.monster.mode = "NU";
        pet.monster.hit_points = pet.monster.stats.hit_points = 100;
        pet.monster.stats.to_hit = pet.to_hit_unscaled = 200;
        return pet;
    };

    const int enchant = data->skills.by_name.at("Enchant");
    const auto& row = *data->skills.get(enchant);
    pet_of("Raise Skeleton", 7001);
    const bool on_pet = cast_at(enchant, 7001, 1);
    assert(on_pet);
    assert(caster.self_states.empty() && caster.pets[0].buffs.size() == 1);
    const auto& buff = caster.pets[0].buffs[0];
    assert(buff.given && buff.level == 5 && buff.until > now);
    const auto env = fight.calc_env();
    for (std::size_t i = 0; i < 3; ++i) assert((*buff.given)[i] == d2d::rules::eval_calc(data->skills, row.aura_calc[i], env, enchant, 5));
    const auto [fire_low, fire_high] = Fight::pet_fire(caster.pets[0]);
    assert(fire_low == (*buff.given)[0] && fire_high == (*buff.given)[1] && fire_low > 0);
    assert(fight.pet_swing(caster.pets[0]).ar_base == 200 + 200 * (*buff.given)[2] / 100);

    const bool with_no_party = cast_at(enchant, partner.id, 0);
    assert(with_no_party);                    // no party: the caster
    assert(partner.self_states.empty() && caster.self_states.size() == 1 && !caster.self_states[0].given);
    caster.self_states.clear();
    caster.party = partner.party = 3;
    const bool on_partner = cast_at(enchant, partner.id, 0);
    assert(on_partner);
    assert(caster.self_states.empty() && partner.self_states.size() == 1 && partner.self_states[0].given == buff.given);
    const bool on_partner_again = cast_at(enchant, partner.id, 0);
    assert(on_partner_again && partner.self_states.size() == 1);
    std::puts("OK: Enchant goes on a pet or a party member with the caster's stats");

    const int unsummon = data->skills.by_name.at("Unsummon");
    pet_of("Hydra", 7002);                                        // its row has no unsummon
    const bool at_nothing = cast_at(unsummon, -1, 1);
    const bool on_hydra = cast_at(unsummon, 7002, 1);
    const bool on_player = cast_at(unsummon, partner.id, 0);
    assert(!at_nothing && !on_hydra && !on_player);
    std::swap(caster.pets, partner.pets);                        // another's
    const bool on_anothers = cast_at(unsummon, 7001, 1);
    assert(!on_anothers);
    std::swap(caster.pets, partner.pets);
    const bool on_own = cast_at(unsummon, 7001, 1);
    assert(on_own);
    const auto gone = std::ranges::find(caster.pets, 7001, [](const Fight::Pet& pet) { return pet.monster.id; });
    const bool on_corpse = cast_at(unsummon, 7001, 1);
    assert(gone != caster.pets.end() && gone->monster.mode == "DT" && !gone->monster.alive() && !on_corpse);
    std::puts("OK: Unsummon takes the caster's own pet");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_cast_on_ally: %s\n", error.what());
    return 1;
}
