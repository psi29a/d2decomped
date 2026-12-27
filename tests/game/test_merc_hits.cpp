// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The merc's hits as game.exe makes them, with the game's MPQs (D2_MPQ_DIR;
// the 1.14d ones with D2_PATCH_INSTALLER): its plain shot (a missile row with no
// Skill: its weapon's damage at SrcDamage, FUN_0064b860) is built from its
// gear as its swing is, so its item_slow slows the monster it strikes; and its
// life steal heals it with no LifeStealDivisor (FUN_0057c420: a hireling's
// leech skips the divisors, 0x57c58a..0x57c597), its skill missiles' (Fire
// Arrow through Fight::strike) as well as its swing's and plain shot's.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data) { std::puts("FAIL: load_game_data failed"); return 1; }
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng rng(7);
    auto made = new_character(*data, 0, "Archer", false, true, rng);
    Character character;
    character.character_class = 0;
    character.name = "Archer";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    // A ring on the merc: item_slow 40 and 50 % life steal (the stats alone matter).
    d2d::d2s::Item ring;
    ring.code = "rin";
    ring.location = d2d::d2s::item_location::kEquipped;
    ring.slot = 6;
    // Stats 115 / 116 / 123 / 124 on it too: a player's only (FUN_0057d9b0 calls FUN_0057d8a0 for attacker type 0).
    ring.props = { { d2d::d2s::kItemSlow, 0, 40 }, { d2d::d2s::kLifeDrainMinDamage, 0, 50 }, { d2d::d2s::kIgnoreTargetDefense, 0, 1 },
                   { d2d::d2s::kTargetDefensePercent, 0, 50 }, { d2d::d2s::kDemonToHit, 0, 100 }, { d2d::d2s::kUndeadToHit, 0, 100 } };
    character.merc_items.push_back(std::move(ring));
    // And a short bow: a weaponless merc's arrow reads its stats 21 / 22, none (FUN_0064b860), so no physical to leech.
    d2d::d2s::Item bow;
    bow.code = "sbw";
    bow.location = d2d::d2s::item_location::kEquipped;
    bow.slot = d2d::d2s::body_location::kRightArm;
    bow.identified = true;
    character.merc_items.push_back(std::move(bow));
    World world(&*data, -1, -1);
    world.enter(character);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    Monster merc;
    merc.stats.hit_points = merc.hit_points = 200;
    merc.set_life_fine(50 * 256);
    merc.unit.x = actor.player.x + 1; merc.unit.y = actor.player.y;
    actor.merc = merc;
    actor.merc_st.level = 20;
    actor.merc_st.life = 200;                              // its max life: merc_max_life
    assert(fight.merc_fighter().item_slow == 40 && fight.merc_fighter().life_steal == 50);
    {
        const auto merc_fighter = fight.merc_fighter();
        assert(merc_fighter.ignore_target_def == 0 && merc_fighter.target_def_pct == 0 && merc_fighter.demon_tohit == 0 && merc_fighter.undead_tohit == 0);
    }

    const auto zombie = int(data->monsters.by_id.at("zombie1"));
    d2d::rules::Rng make_rng{ 3 };
    fight.monsters.push_back(make_monster(*data, zombie, actor.player.x + 4, actor.player.y, make_rng, 0));
    auto& struck = fight.monsters.back();
    struck.stats.hit_points = struck.hit_points = 100000;
    struck.stats.armor_class = 0;
    // Its swing (merc_strike): its life steal heals it, with no LifeStealDivisor.
    for (int swing = 0; swing < 50 && actor.merc->life_fine() <= 50 * 256; ++swing) fight.merc_strike(fight.monsters.size() - 1, {}, 1000);
    assert(actor.merc->life_fine() > 50 * 256);
    std::printf("OK: the merc's swing heals it by its life steal (%d/256 -> %d/256)\n", 50 * 256, actor.merc->life_fine());
    actor.merc->set_life_fine(50 * 256);
    // At a converted monster (FUN_00554200) its blow is dropped with the hooks undrawn: Crushing Blow steps no seed.
    const auto seed_after = [&](int crushing, int align) {
        auto& props = actor.character.merc_items.front().props;
        props.push_back({ d2d::d2s::kCrushingBlow, 0, crushing });
        struck.align = align;
        struck.hit_points = 100000;
        actor.merc->seed = d2d::rules::Rng{ 11 };
        struck.seed = d2d::rules::Rng{ 12 };
        fight.merc_strike(fight.monsters.size() - 1, {}, 1000);
        props.pop_back();
        struck.align = 0;
        return actor.merc->seed.low;
    };
    assert(seed_after(50, 0) != seed_after(0, 0));
    assert(seed_after(50, 2) == seed_after(0, 2));
    struck.hit_points = 100000;
    actor.merc->set_life_fine(50 * 256);
    const auto& arrow = data->missiles.at("arrow");
    // Nor does its arrow (FUN_0057c6c0 returns before the walk for a unit that's no foe).
    const auto seed_after_arrow = [&](int crushing, int align) {
        auto& props = actor.character.merc_items.front().props;
        props.push_back({ d2d::d2s::kCrushingBlow, 0, crushing });
        struck.align = align;
        struck.hit_points = 100000;
        actor.merc->seed = d2d::rules::Rng{ 11 };
        struck.seed = d2d::rules::Rng{ 12 };
        Missile missile{ &arrow, struck.unit.x, struck.unit.y, 0, 0, 0, 1000, 2000, {} };
        missile.by_merc = true;
        missile.level = 20;
        fight.plain_missile_hits(missile, fight.monsters.size() - 1, 1000);
        props.pop_back();
        struck.align = 0;
        return actor.merc->seed.low;
    };
    assert(seed_after_arrow(50, 0) != seed_after_arrow(0, 0));
    assert(seed_after_arrow(50, 2) == seed_after_arrow(0, 2));
    struck.hit_points = 100000;
    actor.merc->set_life_fine(50 * 256);
    struck.slow_until = 0;                                 // its swings slowed it too: only the arrow's slow may count
    struck.slow_speed = struck.slow_rate = 0;
    bool landed = false;
    for (int shot = 0; shot < 50 && !landed; ++shot) {
        Missile missile{ &arrow, struck.unit.x, struck.unit.y, 0, 0, 0, 1000, 2000, {} };
        missile.by_merc = true;
        missile.level = 20;
        fight.plain_missile_hits(missile, fight.monsters.size() - 1, 1000);
        landed = struck.slow_until > 0;
    }
    assert(landed && struck.slow_speed == 40);
    assert(actor.merc->life_fine() > 50 * 256);
    // A blow the merc struck heals it alone, by_player or not (its skill missiles land by_player): the player keeps its life.
    actor.character.stats.values[d2d::d2s::kLife] = 256;
    actor.merc->set_life_fine(50 * 256);
    d2d::rules::Blow leeched{ .hit = true };
    leeched.damage = 1;
    leeched.life = 512;
    fight.land(fight.monsters.size() - 1, leeched, true, 1000, fight.merc_foe_id());
    assert(actor.character.stats.values[d2d::d2s::kLife] == 256 && actor.merc->life_fine() == 50 * 256 + 512);
    std::printf("OK: the merc's arrow slows a zombie by its gear's 40 and its life steal heals it (%d/256 -> %d/256)\n", 50 * 256, actor.merc->life_fine());
    // Its Fire Arrow (a skill missile, Fight::strike on merc_target) under a LifeStealDivisor of 1000: still no divisor.
    const_cast<GameData&>(*data).life_steal_divisor[0] = 1000;
    actor.merc->set_life_fine(50 * 256);
    const int fire_arrow = data->skills.by_name.at("Fire Arrow");
    for (int shot = 0; shot < 50 && actor.merc->life_fine() <= 50 * 256; ++shot) {
        Missile missile{ &data->missiles.at("firearrow"), struck.unit.x, struck.unit.y, 0, 0, 0, 1000, 2000, {} };
        missile.by_merc = true; missile.friendly = true;
        missile.skill = fire_arrow;
        missile.level = 5;
        fight.strike(missile, fight.monsters.size() - 1, 1000, {}, nullptr);
    }
    std::printf("the merc's Fire Arrow at divisor 1000: %d/256 -> %d/256\n", 50 * 256, actor.merc->life_fine());
    assert(actor.merc->life_fine() - 50 * 256 >= 128);   // divisor 1000 would round a ~500/256 leech to 0
    std::puts("OK: the merc's skill missile leeches with no LifeStealDivisor (merc_target)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_merc_hits: %s\n", error.what());
    return 1;
}
