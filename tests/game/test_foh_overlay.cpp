// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Fist of the Heavens' cast (do 80, FUN_005d0670) at a monster through the REAL Fight: its missile at the target, and
// its srvoverlay (Skills.txt +0x4e, handofgod) on the target as a one-shot (0x5d0734..0x5d0752, FUN_00621e40) when
// the row is in Overlay.txt. Needs the game data.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <overlays.hpp>
#include <player_relations.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string_view>
#include <utility>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng rng{ 7 };
    auto made = new_character(*data, d2d::d2s::kPaladin, "Heavens", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kPaladin;
    character.name = "Heavens";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    world.level = &open;
    world.fight.enter(&open);
    std::uint32_t now = 1000 * kTickMs;
    world.tick({}, now, now - kTickMs);
    auto& fight = world.fight;
    auto* actor = world.actor;
    fight.skill_level = [](int) { return 1; };
    actor->character.stats.values[d2d::d2s::kMana] = 100 << 8;
    using MonType = decltype(data->monsters.types)::value_type;
    const auto zombie = std::ranges::find(data->monsters.types, std::string_view("zombie1"), &MonType::id);
    assert(zombie != data->monsters.types.end());
    Monster foe;
    foe.type = int(zombie - data->monsters.types.begin());
    foe.hit_points = foe.stats.hit_points = 100000;
    foe.unit.x = actor->player.x + 4.f;
    foe.unit.y = actor->player.y;
    fight.monsters.clear();
    fight.monsters.push_back(std::move(foe));

    const int fist = data->skills.by_name.at("Fist of the Heavens");
    const int hand = data->overlay_row("handofgod");
    assert(hand >= 0 && data->skills.get(fist)->srvoverlay == "handofgod");
    const auto& target = fight.monsters.front();
    actor->attack_mon = 0;
    assert(fight.cast_missile(fist, target.unit.x, target.unit.y, now));
    for (int frame = 0; frame < 40 && target.one_shots.empty(); ++frame) {   // on to the cast frame
        now += kTickMs;
        world.tick({}, now, now - kTickMs);
    }
    assert(std::ranges::contains(target.one_shots, hand, &d2d::rules::OneShot::row));
    // Player target through the command path, distinct from a monster slot.
    auto& rival = world.add_player();
    rival.own_screen = true;
    world.act_as(rival);
    world.take_character(character);
    world.act_as(*actor);
    rival.player.x = actor->player.x + 2.f;
    rival.player.y = actor->player.y;
    actor->relations.add(actor->id, rival.id, false);
    rival.relations.add(rival.id, actor->id, false);
    actor->relations.set(actor->id, rival.id, d2d::rules::kRelationHostile, true);
    fight.monsters.clear();
    fight.missiles.clear();
    fight.pending.clear();
    for (int i = 0; i < 50; ++i) {
        now += kTickMs;
        world.tick({}, now, now - kTickMs);
    }
    assert(fight.may_strike(rival));
    assert(fight.hero_of(rival.id) == &rival);
    fight.skill_level = [](int) { return 1; };
    actor->character.stats.values[d2d::d2s::kMana] = 100 << 8;
    world.apply(cmd::UseSkill{ .skill = fist, .x = rival.player.x, .y = rival.player.y, .unit = rival.id, .unit_type = 0 }, now);
    for (int i = 0; i < 40 && rival.one_shots.empty(); ++i) {
        now += kTickMs;
        world.tick({}, now, now - kTickMs);
    }
    assert(std::ranges::contains(rival.one_shots, hand, &d2d::rules::OneShot::row));
    const auto found = std::ranges::find(fight.missiles, fist, &Missile::skill);
    assert(found != fight.missiles.end() && found->target == -1 && found->target_id == rival.id);
    assert(found->x == rival.player.x && found->y == rival.player.y);
    auto delayed = *found;
    rival.player.x += 1.f;
    fight.pending.clear();
    rival.player_blows.clear();
    fight.burst(delayed, delayed.dies);
    assert(rival.player_blows.size() == 1);
    assert(fight.pending.size() == 1 && fight.pending.front().x == delayed.x);
    actor->relations.set(actor->id, rival.id, d2d::rules::kRelationHostile, false);
    auto peaceful = *found;
    fight.pending.clear();
    fight.burst(peaceful, peaceful.dies);
    assert(rival.player_blows.size() == 1 && fight.pending.empty());
    std::printf("OK: Fist of the Heavens puts handofgod (row %d) on its target\n", hand);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_foh_overlay: %s\n", error.what());
    return 1;
}
