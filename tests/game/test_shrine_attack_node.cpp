// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The combat shrine's rating (FUN_005839b0 -> FUN_00583840 -> FUN_00583740) takes Attack's node (skill 0),
// so the weapon's melee mastery: a Barbarian with javelins in hand whose last skill was Throw (whose own
// fighter holds Throwing Mastery's to-hit, FUN_00645720) gets the same boost as after Attack. Needs the
// 1.14d game data.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <npc.hpp>
#include <rules.hpp>
#include <shrines.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

using namespace d2d::game;

namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: 1.14d's tables: set D2_PATCH_INSTALLER\n"); return D2D_TEST_SKIPPED; }
    const auto combat_row = std::ranges::find(data->shrines, 7, &d2d::rules::ShrineRow::code);
    assert(combat_row != data->shrines.end());
    const int combat = int(combat_row - data->shrines.begin());

    d2d::rules::Rng made_rng{ 7 };
    auto made_character = new_character(*data, d2d::d2s::kBarbarian, "Headless", false, true, made_rng);
    Character character;
    character.character_class = d2d::d2s::kBarbarian;
    character.name = "Headless";
    character.header = made_character.header;
    character.stats = made_character.stats;
    character.items = std::move(made_character.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    Level open;
    open.id = d2d::rules::level_ids::kBloodMoor;
    open.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    auto& shrine = open.npcs.emplace_back();
    shrine.operate_fn = 2; shrine.shrine = combat; shrine.x = 2.f; shrine.y = 2.f;
    world.level = &open;
    world.swap_npcs(nullptr);

    namespace loc = d2d::d2s::item_location;
    namespace body = d2d::d2s::body_location;
    auto& items = world.actor->character.items;
    std::erase_if(items, [](const d2d::d2s::Item& item) { return item.location == loc::kEquipped && (item.slot == body::kRightArm || item.slot == body::kLeftArm); });
    auto& javelins = items.emplace_back();
    javelins.code = "jav"; javelins.location = loc::kEquipped; javelins.slot = body::kRightArm; javelins.id = 9102; javelins.quantity = 5;
    const int throwing = data->skills.by_name.at("Throwing Mastery"), spear = data->skills.by_name.at("Spear Mastery");
    world.fight.skill_level = [&](int id) { return id == throwing ? 20 : id == spear ? 1 : 0; };
    world.fight.skill_base = world.fight.skill_level;

    std::uint32_t now_ms = 1000 * 40;
    const auto boost_after = [&](const char* skill) {
        world.actor->attack_skill = data->skills.by_name.at(skill);
        world.actor->boost = {};                   // the last shrine's to-hit off before the fighters are made
        world.fight.update_fighters(now_ms);
        world.operated.clear();
        world.operate(0, now_ms);
        now_ms += 40;
        const auto& stats = world.actor->boost.stats;
        const auto tohit = std::ranges::find(stats, d2d::d2s::kToHit, &std::pair<int, int>::first);
        assert(tohit != stats.end());
        return std::pair{ tohit->second, world.actor->player_combat.ar_pct };
    };
    const auto [after_attack, attack_pct] = boost_after("Attack");
    const auto [after_throw, throw_pct] = boost_after("Throw");
    std::printf("combat shrine to-hit: %d after Attack, %d after Throw (the fighter's %%: %d, %d)\n", after_attack, after_throw, attack_pct, throw_pct);
    assert(throw_pct != attack_pct);       // Throw's own fighter does hold another mastery
    assert(after_throw == after_attack);   // the shrine took Attack's node both times
    return 0;
} catch (const std::exception& error) {
    std::printf("test_shrine_attack_node: %s\n", error.what());
    return 1;
}
