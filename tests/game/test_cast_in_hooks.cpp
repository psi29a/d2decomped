// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A skill on hit (198, FUN_005c0470) cast inside its hook (Fight::cast_in_hooks): its draws on the wearer's seed come
// before an older hook's (Howl's here), and a landed blow casts it once: the player's swing and the merc's. tools/emu/item_hook_order.py --casting is the walk's oracle. Needs the game data; SKIPs without it.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
#include <d2s.hpp>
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
#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

// The seed a real cast leaves to the next hook, then each blow's path.
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded) { std::puts("SKIP: no game data"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;
    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(data, d2d::d2s::kSorceress, "Mira", true, true, rng);
    character.name = "Mira";
    character.header = made.header;
    character.stats = made.stats;
    character.items = std::move(made.items);
    const auto staff = std::ranges::find(character.items, std::string("sst"), &d2d::d2s::Item::code);
    assert(staff != character.items.end());
    const auto staff_index = std::size_t(staff - character.items.begin());
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    Level open = *data.level(d2d::rules::level_ids::kBloodMoor);
    world->level = &open;
    world->fight.enter(&open);
    auto& fight = world->fight;
    auto* actor = world->actor;
    const std::uint32_t now = 100000;
    const auto hang = [&](std::vector<d2d::d2s::ItemProp>& props, int skill, int howl) {
        std::erase_if(props, [](const d2d::d2s::ItemProp& prop) {
            return (prop.stat >= d2d::rules::kStatSkillOnAttack && prop.stat <= d2d::rules::kStatSkillOnGetHit) || prop.stat == d2d::rules::kStatHowl;
        });
        props.push_back(d2d::d2s::ItemProp{ .stat = d2d::rules::kStatSkillOnHit, .param = skill << 6 | 5, .value = 100 });
        if (howl > 0) props.push_back(d2d::d2s::ItemProp{ .stat = d2d::rules::kStatHowl, .value = howl });
    };
    const auto zombie = [&]() -> Monster& {
        fight.monsters.clear();
        auto& monster = fight.monsters.emplace_back();
        monster.type = data.monsters.row("zombie1");
        if (monster.type < 0) throw std::invalid_argument("no MonStats row zombie1");
        monster.npc = data.mon_npc[std::size_t(monster.type)];
        monster.id = 9100;
        monster.stats.level = 1;
        monster.hit_points = monster.stats.hit_points = 5000;
        monster.unit.x = actor->player.x + 0.6f; monster.unit.y = actor->player.y + 0.6f;
        set_mode(data, monster, "NU", now);
        fight.pending.clear();
        return monster;
    };

    // The first skill whose item cast draws on the wearer's seed, then Howl's roll.
    int drawing = -1;
    for (int id = 1; drawing < 0 && id < 357; ++id) {
        const auto* skill = data.skills.get(id);
        if (!skill || skill->item_effect == 0 || !fight.missile_skill(*skill)) continue;
        zombie();
        actor->seed = d2d::rules::Rng{ 1 };
        if (fight.item_cast({ .skill = id, .level = 5, .target = 0, .item_flag = true }, now) && actor->seed.low != 1) drawing = id;
    }
    if (drawing < 0) throw std::runtime_error("no item cast draws on the wearer's seed");
    auto& staff_props = actor->character.items[staff_index].props;
    hang(staff_props, drawing, 64);
    fight.gear_worn(now);
    const auto order = fight.hit_hook_order(false);
    assert(order.size() == 2 && order[0].stat == d2d::rules::kStatSkillOnHit && order[1].stat == d2d::rules::kStatHowl);
    int moved = 0;
    for (std::uint32_t start = 1; start <= 100; ++start) {
        // What the walk should leave: the skill's roll, the cast's draws, Howl's.
        zombie();
        actor->seed = d2d::rules::Rng{ start };
        const int roll = int(actor->seed.next() % 100u);
        d2d::rules::Rng no_cast = actor->seed;
        fight.item_event_skill(d2d::rules::event_skill(order[0]), false, 0, true, true, now, roll);
        const bool howls = d2d::rules::howl_roll(64, actor->seed);
        const auto after = actor->seed;
        moved += d2d::rules::howl_roll(64, no_cast) != howls;

        zombie();
        actor->seed = d2d::rules::Rng{ start };
        d2d::rules::Fighter fighter;
        fighter.hook_order = order;
        fighter.item_howl = 64;
        fight.cast_in_hooks(fighter, 0, false, now);
        d2d::rules::Blow blow{ .hit = true };
        d2d::rules::strike_hooks(blow, fighter, fight.target_of(0), 1, actor->seed);
        const auto* howl = d2d::rules::rolled_hook(blow.hook_rolls, d2d::rules::kStatHowl);
        const auto* cast = d2d::rules::rolled_hook(blow.hook_rolls, d2d::rules::kStatSkillOnHit, order[0].layer);
        assert(howl && (howl->result > 0) == howls && cast && cast->cast && cast->result == roll);
        assert(actor->seed.low == after.low && actor->seed.high == after.high);
    }
    assert(moved > 0);                                             // Howl's roll before the cast's draws would differ
    std::printf("OK: Howl's hook draws after skill %d's cast (%d of 100 rolls moved)\n", drawing, moved);

    // Each path casts a landed blow's Nova once, 64 missiles, and none on a miss.
    const int nova = data.skills.by_name.at("Nova");
    hang(staff_props, nova, 0);
    int player_hits = 0, merc_hits = 0;
    for (std::uint32_t start = 1; start <= 40; ++start) {
        auto& target = zombie();
        actor->attack_mon = 0;
        actor->seed = d2d::rules::Rng{ start };
        fight.hit(now, 5.f);
        const bool landed = target.hit_points < 5000 || target.life_frac > 0;
        assert(fight.pending.size() == (landed ? 64u : 0u));
        player_hits += landed;
    }
    auto worn = actor->character.items[staff_index];
    std::erase_if(staff_props, [](const d2d::d2s::ItemProp& prop) { return prop.stat == d2d::rules::kStatSkillOnHit; });
    actor->character.merc_items.assign(1, worn);
    auto& merc = actor->merc.emplace(zombie());
    merc.hit_points = merc.stats.hit_points = 500;
    actor->merc_st.level = 30; actor->merc_st.life = 500; actor->merc_st.dmg_min = 5; actor->merc_st.dmg_max = 10;
    fight.gear_worn(now);
    for (std::uint32_t start = 1; start <= 40; ++start) {
        auto& target = zombie();
        actor->merc->seed = d2d::rules::Rng{ start };
        fight.merc_strike(0, {}, now);
        const bool landed = target.hit_points < 5000 || target.life_frac > 0;
        assert(fight.pending.size() == (landed ? 64u : 0u) && !fight.merc_blow);
        merc_hits += landed;
    }
    // A dead merc's blow casts nothing.
    actor->merc->hit_points = 0;
    for (std::uint32_t start = 1; start <= 40; ++start) {
        zombie();
        actor->merc->seed = d2d::rules::Rng{ start };
        fight.merc_strike(0, {}, now);
        assert(fight.pending.empty());
    }
    assert(player_hits > 0 && merc_hits > 0);
    std::printf("OK: one cast a landed blow (%d of the player's, %d of the merc's)\n", player_hits, merc_hits);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_cast_in_hooks: %s\n", error.what());
    return 1;
}
