// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A pet's enemy aura (an Iron Golem's from its item: Holy Fire) on a player its owner is hostile to: the pulse's
// walk (FUN_005cf3a0 -> FUN_0056b7e0) takes a unit of type 0 through the aurafilter (0xa783 has kPlayers and
// kEnemies: FUN_00554200), the record landing as the pet's (Hero::pet_hits, the golem the striker). A friendly
// player takes nothing. Needs the game data; SKIPs without it.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <player_relations.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

auto made_character(const GameData& data, int character_class, const char* name, d2d::rules::Rng& rng) -> Character {
    auto made = new_character(data, character_class, name, false, true, rng);
    Character character;
    character.character_class = character_class;
    character.name = name;
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    return character;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded || !loaded->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;
    d2d::rules::Rng rng{ 7 };
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(made_character(data, 2, "Smith", rng));
    auto& owner = world->lead();
    auto& struck = world->add_player();
    struck.own_screen = true;
    world->act_as(struck);
    world->take_character(made_character(data, 4, "Struck", rng));
    Level open = *data.level(d2d::rules::level_ids::kBloodMoor);
    world->level = &open;
    world->fight.enter(&open);
    auto& fight = world->fight;
    world->act_as(owner);
    const int clay_id = data.skills.by_name.at("Clay Golem");
    const auto& clay_row = *data.skills.get(clay_id);
    fight.skill_level = [&](int skill) { return skill == clay_id ? 1 : 0; };
    fight.skill_base = fight.skill_level;
    fight.monsters.clear();
    owner.pets.clear();
    fight.summon_one(clay_row, data.monsters.row(clay_row.summon), 1, fight.calc_env(), owner.player.x + 1.f, owner.player.y, 100000);
    auto& golem = owner.pets.back();
    golem.aura = data.skills.by_name.at("Holy Fire");
    golem.aura_level = 10;
    struck.player.x = golem.monster.unit.x + 1.f;
    struck.player.y = golem.monster.unit.y;
    std::uint32_t now = 100000;
    const auto pulse = [&] {
        golem.aura_next = 0;
        world->act_as(owner);
        fight.pet_aura(golem, now);
        now += 40;
    };
    pulse();
    assert(struck.pet_hits.empty());                                    // a friend: none
    owner.relations.add(owner.id, struck.id, false);
    struck.relations.add(struck.id, owner.id, false);
    owner.relations.set(owner.id, struck.id, d2d::rules::kRelationHostile, true);
    pulse();
    assert(struck.pet_hits.size() == 1 && struck.pet_hits.front().hits == 1 && struck.pet_hits.front().damage > 0);
    assert(struck.pet_hits.front().striker_id == golem.monster.id && struck.player_blows.empty());
    std::puts("OK: a pet's Holy Fire burns a player its owner is hostile to, as the pet's");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_pet_aura_player: %s\n", error.what());
    return 1;
}
