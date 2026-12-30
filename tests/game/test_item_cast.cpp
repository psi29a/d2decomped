// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// An item event's cast (FUN_005fdca0 -> FUN_005fda80 -> FUN_0056f7f0 with the item argument 1): Skills.txt's
// ItemEffect / ItemTarget / ItemTgtDo as loaded; a Nova with the flag is ItemEffect 36's ring centred on the
// target (FUN_005d4db0 -> FUN_0056d400, its stack unit the target), none without one; without the flag the
// caster's own ring (srvdofunc 22); a Fire Bolt flies from the caster; no row with ItemEffect 0 goes, nor a skill
// not InTown in town; no mana is spent. Needs the game data; SKIPs without it.

#include <ai.hpp>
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
#include <rules.hpp>
#include <skills.hpp>
#include <spawning.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

// The item casts' checks in turn (FUN_005fda80).
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded) { std::puts("SKIP: no game data"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;
    const auto skill_id = [&](const char* name) { return data.skills.by_name.at(name); };
    const auto& nova = *data.skills.get(skill_id("Nova"));
    assert(nova.item_effect == 36 && nova.item_target == 0 && !nova.item_tgt_do);
    assert(data.skills.get(skill_id("Chain Lightning"))->item_effect == 151);
    const auto& teleport = *data.skills.get(skill_id("Teleport"));
    assert(teleport.item_effect == 1 && teleport.item_target == 2 && teleport.item_tgt_do);
    assert(data.skills.get(skill_id("Poison Explosion"))->item_target == 3);
    assert(data.skills.get(skill_id("Bone Spirit"))->item_target == 4);
    assert(data.skills.get(skill_id("Bash"))->item_effect == 0);

    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(data, d2d::d2s::kSorceress, "Mira", true, true, rng);
    character.name = "Mira";
    character.header = made.header;
    character.stats = made.stats;
    character.items = std::move(made.items);
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    Level open = *data.level(d2d::rules::level_ids::kBloodMoor);
    world->level = &open;
    world->fight.enter(&open);
    auto& fight = world->fight;
    auto* actor = world->actor;
    const std::uint32_t now = 100000;
    auto& target = fight.monsters.emplace_back();
    target.type = data.monsters.row("zombie1");
    if (target.type < 0) throw std::invalid_argument("no MonStats row zombie1");
    target.npc = data.mon_npc[std::size_t(target.type)];
    target.id = 9100;
    target.stats.level = 1;
    target.hit_points = target.stats.hit_points = 5000;
    target.unit.x = actor->player.x + 4; target.unit.y = actor->player.y;
    set_mode(data, target, "NU", now);
    const Monster victim = target;                          // a second one, after `monsters` is cleared
    const float player_x = actor->player.x, player_y = actor->player.y, target_x = target.unit.x, target_y = target.unit.y;
    // What the cast made waits in Fight::pending for the next update.
    const auto all_from = [&](float x, float y) {
        return !fight.pending.empty() && std::ranges::all_of(fight.pending, [&](const auto& missile) { return std::hypot(missile.x - x, missile.y - y) < 1.f; });
    };
    const auto mana = actor->character.stats.values[d2d::d2s::kMana];

    // With the flag: the ring round the target; no mana.
    fight.pending.clear();
    const bool ring = fight.item_cast({ .skill = nova.id, .level = 5, .target = 0, .item_flag = true }, now);
    assert(ring);
    assert(fight.pending.size() == 64 && all_from(target_x, target_y));
    assert(actor->character.stats.values[d2d::d2s::kMana] == mana);
    // Without one: nothing.
    fight.pending.clear();
    const bool no_target = fight.item_cast({ .skill = nova.id, .level = 5, .target = -1, .item_flag = true }, now);
    assert(!no_target && fight.pending.empty());
    // Without the flag: the caster's own ring.
    const bool own_ring = fight.item_cast({ .skill = nova.id, .level = 5, .target = 0 }, now);
    assert(own_ring);
    assert(fight.pending.size() == 64 && all_from(player_x, player_y));
    // A Fire Bolt from the caster.
    fight.pending.clear();
    const bool bolt = fight.item_cast({ .skill = skill_id("Fire Bolt"), .level = 3, .target = 0, .item_flag = true }, now);
    assert(bolt);
    assert(fight.pending.size() == 1 && all_from(player_x, player_y));
    // No ItemEffect: no cast.
    const bool bash = fight.item_cast({ .skill = skill_id("Bash"), .level = 3, .target = 0, .item_flag = true }, now);
    assert(!bash);
    // ItemTarget 2 (Teleport): the first spot the caster's seed rolls that FUN_0064d870 finds open, its units'
    // footprints too (the frame's Crowd): a unit standing on the first roll sends it to a later one.
    {
        fight.pending.clear();
        fight.monsters.clear();
        actor->pmode = -1;
        auto replay = actor->seed;
        const int at_x = int(std::floor(actor->player.x * 5)), at_y = int(std::floor(actor->player.y * 5));
        const int first_x = int(replay.next() % 40u) - 20 + at_x, first_y = int(replay.next() % 40u) - 20 + at_y;
        const float first_cx = (float(first_x) + 0.5f) / 5, first_cy = (float(first_y) + 0.5f) / 5;
        if (!open.unit_blocked(first_cx, first_cy, actor->player.shape)) {
            UnitState stander;
            stander.x = first_cx; stander.y = first_cy;
            const Crowd crowd{ { &stander }, {} };
            fight.frame_crowd = &crowd;
            const float from_x = actor->player.x, from_y = actor->player.y;
            static_cast<void>(fight.item_cast({ .skill = teleport.id, .level = 1, .item_flag = true }, now));
            fight.frame_crowd = nullptr;
            const bool moved = actor->player.x != from_x || actor->player.y != from_y;
            assert(!moved || std::hypot(actor->player.x - first_cx, actor->player.y - first_cy) > 0.1f);
            std::printf("teleport with a unit on the first roll (%d, %d): moved %d\n", first_x, first_y, int(moved));
        }
    }

    // +8 & 2 starts: Bone Prison (19, LAB_005c3270) wants a target unit; Hydra (14, FUN_005c9220) a point in the
    // caster's near rooms.
    {
        auto& struck = fight.monsters.emplace_back(victim);
        struck.unit.x = actor->player.x + 1; struck.unit.y = actor->player.y;
        actor->pmode = -1;
        fight.pending.clear();
        const bool no_unit = fight.item_cast({ .skill = skill_id("Bone Prison"), .level = 3, .item_flag = true }, now);
        assert(!no_unit && actor->pets.empty());
        const bool on_unit = fight.item_cast({ .skill = skill_id("Bone Prison"), .level = 3, .target = 0, .item_flag = true }, now);
        assert(on_unit);
        actor->pets.clear();
        // A point the caster sees but no near room holds: only the start refuses it.
        const auto& hydra = *data.skills.get(skill_id("Hydra"));
        std::optional<std::pair<float, float>> distant;
        for (int step = 8; step < 60 && !distant; ++step)
            for (const auto& [across, down] : { std::pair{ 1, 0 }, std::pair{ -1, 0 }, std::pair{ 0, 1 }, std::pair{ 0, -1 }, std::pair{ 1, 1 }, std::pair{ -1, -1 } }) {
                const float to_x = actor->player.x + float(across * step), to_y = actor->player.y + float(down * step);
                if (fight.start_sight_open(hydra, to_x, to_y, std::pair{ actor->player.x, actor->player.y })
                    && !leap_point_open(data, open, actor->player.x, actor->player.y, int(std::floor(to_x * 5)), int(std::floor(to_y * 5)), false, &fight.spawning)) {
                    distant = std::pair{ to_x, to_y };
                    break;
                }
            }
        assert(distant);
        const bool far_hydra = fight.item_cast({ .skill = hydra.id, .level = 3, .item_flag = true, .spot = distant }, now);
        assert(!far_hydra && actor->pets.empty());
        const bool near_hydra = fight.item_cast({ .skill = skill_id("Hydra"), .level = 3, .target = 0, .item_flag = true }, now);
        assert(near_hydra);
        actor->pets.clear();
        fight.monsters.clear();
    }

    // The merc's Chilling Armor (Fortitude when struck): its aurastats go on; Cyclone Armor's pool
    // with it (test_merc_armors spends one).
    {
        actor->merc_st.level = 30; actor->merc_st.def = 200; actor->merc_st.life = 500;
        auto& merc = actor->merc.emplace(victim);
        merc.hit_points = 500;
        const auto before = fight.merc_fighter().armor;
        const bool cyclone = fight.item_cast({ .skill = skill_id("Cyclone Armor"), .level = 5, .merc = true, .item_flag = true }, now);
        assert(cyclone && actor->merc_self_states.size() == 1);
        actor->merc_self_states.clear();
        const bool chilling = fight.item_cast({ .skill = skill_id("Chilling Armor"), .level = 5, .merc = true, .item_flag = true }, now);
        assert(chilling && actor->merc_self_states.size() == 1);
        assert(before && fight.merc_fighter().armor && fight.merc_fighter().armor->pct > before->pct);
        actor->merc.reset();
        actor->merc_self_states.clear();
    }

    // In town a skill not InTown doesn't go.
    Level town = *data.level(d2d::rules::level_ids::kRogueEncampment);
    world->level = &town;
    world->fight.enter(&town);
    fight.monsters.clear();
    fight.pending.clear();
    const bool town_cast = fight.item_cast({ .skill = nova.id, .level = 5, .target = -1 }, now);
    assert(!town_cast && fight.pending.empty());
    std::puts("OK: item casts (FUN_005fda80, ItemEffect 36's ring on the target)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_item_cast: %s\n", error.what());
    return 1;
}
