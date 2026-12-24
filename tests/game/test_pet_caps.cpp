// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The player's pet caps follow its skill list (FUN_00575900 ->
// FUN_00575850): a lower Raise Skeleton level lowers the skeletons' cap
// (its petmax) and the oldest go first; a worn item's Raise Skeleton
// charges with charges left are a node too, at their own level, and one
// with none left is gone (the stat hook at 0x55b800); no node naming the
// type cuts them to PetType basemax (0 for skeleton). Needs the 1.14d game
// data.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng rng{ 7 };
    auto made = new_character(*data, d2d::d2s::kNecromancer, "Bones", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kNecromancer;
    character.name = "Bones";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    const auto& raise = *data->skills.get(data->skills.by_name.at("Raise Skeleton"));
    int level = 10;
    world.fight.skill_level = [&](int id) { return id == raise.id ? level : 0; };
    world.fight.skill_base = world.fight.skill_level;
    auto& actor = *world.actor;
    actor.pets.clear();
    const auto env = world.fight.calc_env();
    const auto cap_at = [&](int lvl) { return std::max(d2d::rules::eval_calc(data->skills, raise.petmax, env, raise.id, lvl), 1); };
    const int type = data->monsters.row(raise.summon);
    assert(type >= 0);
    // The ones cut fall dead with no killer (FUN_00574450), off their list: counted, then buried.
    std::size_t fallen = 0;
    const auto bury = [&] { fallen += std::erase_if(actor.pets, [](const Fight::Pet& pet) { return pet.monster.mode == "DT" && pet.unlisted && !pet.monster.alive(); }); };
    std::vector<int> ids;
    for (int made_count = 0; made_count < cap_at(10); ++made_count)
        ids.push_back(world.fight.summon_one(raise, type, level, env, actor.player.x, actor.player.y, 40000));
    assert(int(actor.pets.size()) == cap_at(10) && cap_at(10) > cap_at(4));
    level = 4;
    world.fight.pets_recap(40000);
    bury();
    assert(int(actor.pets.size()) == cap_at(4) && int(fallen) == cap_at(10) - cap_at(4));
    for (std::size_t kept = 0; kept < actor.pets.size(); ++kept)   // the oldest went
        assert(actor.pets[kept].monster.id == ids[ids.size() - actor.pets.size() + kept]);
    // No skill point left, but a worn wand's level-2 Raise Skeleton charges (charges left): its entry is the
    // node, at its own level.
    namespace loc = d2d::d2s::item_location;
    namespace body = d2d::d2s::body_location;
    d2d::d2s::Item& wand = actor.character.items.emplace_back();
    wand.code = "wnd"; wand.location = loc::kEquipped; wand.slot = body::kRightArm; wand.id = 9001;
    wand.props = { d2d::d2s::ItemProp{ .stat = d2d::d2s::kChargedSkill, .param = raise.id << 6 | 2, .value = 5 << 8 | 3 } };
    level = 0;
    world.fight.pets_recap(40000);
    bury();
    std::printf("on the wand's charges (level 2): %zu skeletons, cap %d\n", actor.pets.size(), cap_at(2));
    assert(int(actor.pets.size()) == std::min(cap_at(4), cap_at(2)));
    // A cast from those charges reads level 2 through skill_level; the skill's own node is still level 4's.
    level = 4;
    actor.item_charge = charged_skills(actor.character.items).front();
    for (int tries = 0; int(actor.pets.size()) < cap_at(4) && tries < 50; ++tries) world.fight.summon_one(raise, type, 4, env, actor.player.x, actor.player.y, 40000);
    assert(int(actor.pets.size()) == cap_at(4));
    world.fight.pets_recap(40000);
    bury();
    assert(int(actor.pets.size()) == cap_at(4));
    actor.item_charge = {};
    level = 0;
    // The last charge spent: the entry's gone, no node names skeleton, and they go to its basemax (0).
    actor.character.items.back().props.front().value = 5 << 8 | 0;
    world.fight.pets_recap(40000);
    bury();
    assert(actor.pets.empty() && data->pet_type("skeleton") && data->pet_type("skeleton")->base_max == 0);
    // Stock 1.14d PetType.txt group column (FUN_00618d90 +0x8, FUN_00575720):
    // spiritwolf, fenris, and grizzly share group 1; other summons are 0.
    assert(data->pet_type("spiritwolf") && data->pet_type("spiritwolf")->group == 1);
    assert(data->pet_type("fenris") && data->pet_type("fenris")->group == 1);
    assert(data->pet_type("grizzly") && data->pet_type("grizzly")->group == 1);
    assert(data->pet_type("totem") && data->pet_type("totem")->group == 0);
    assert(data->pet_type("raven") && data->pet_type("raven")->group == 0);
    assert(data->pet_type("vine") && data->pet_type("vine")->group == 0);
    std::printf("OK: skeletons cut from %d to %d as Raise Skeleton drops from 10 to 4, to none with no node\n", cap_at(10), cap_at(4));
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pet_caps: %s\n", error.what());
    return 1;
}
