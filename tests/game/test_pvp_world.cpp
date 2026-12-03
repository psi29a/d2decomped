// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A player striking a hostile player in a hosted World: FUN_00554200 makes two players foes by the
// attacker's relation bit 8 (Fight::may_strike), the swing's blow (Fight::hit_player, FUN_0057c060's
// 17 %) lands in the struck player's frame (Hero::player_blows, Fight::hurt_side) with the attacker
// as the striker, so the death names them (killer kind 0, FUN_0054d8a0) and FUN_005357d0's PvP
// branch drops the loss itself and leaves the rest of the purse (World::death_penalty), which 16
// corpses already then lose (bugs.md 121). A NextHit missile's justhit and an area row's burst on a
// player (FUN_005adb00), a burst's walk taking a hostile player (FUN_0056bad0), shift's stand at a player out of reach and a fresh move dropping the attack.
// Needs the game data.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <player_relations.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

namespace filesystem = std::filesystem;
using namespace d2d::game;

namespace {

auto made_character(const GameData& data, const char* name, d2d::rules::Rng& rng) -> Character {
    auto made = new_character(data, 4, name, false, true, rng);   // a barbarian: a sword in hand
    Character character;
    character.character_class = 4;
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
    const char* home = std::getenv("HOME");
    const filesystem::path data_dir = mpq_dir ? filesystem::path(mpq_dir) : filesystem::path(home ? home : "") / "Workspace/private/diablo2";
    if (!filesystem::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? filesystem::path(patch) : filesystem::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: 1.14d's tables: set D2_PATCH_INSTALLER\n"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng rng(7);
    World world(&*data, -1, -1);
    world.enter(made_character(*data, "Striker", rng));
    auto& attacker = world.lead();
    auto& struck = world.add_player();
    struck.own_screen = true;
    world.act_as(struck);
    world.take_character(made_character(*data, "Struck", rng));
    struck.player.x = attacker.player.x + 0.6f;
    struck.player.y = attacker.player.y;

    // Not hostile: no blow. The attacker's own bit 8 toward them is what counts (0x55428c).
    world.act_as(attacker);
    assert(!world.fight.may_strike(struck));
    attacker.relations.add(attacker.id, struck.id, false);           // the join's nodes (FUN_0055b140)
    struck.relations.add(struck.id, attacker.id, false);
    attacker.relations.set(attacker.id, struck.id, d2d::rules::kRelationHostile, true);
    assert(world.fight.may_strike(struck));
    assert(!world.fight.may_strike(attacker));

    // The swing: blows into the struck player's frame, the attacker the striker.
    attacker.attack_player = struck.id;
    int landed = 0;
    for (int swing = 0; swing < 100 && landed == 0; ++swing) {
        world.fight.hit(1000);
        for (const auto& [taken, striker] : struck.player_blows) {
            assert(striker == attacker.id);
            if (taken.hit) ++landed;
        }
        if (landed == 0) struck.player_blows.clear();
    }
    assert(landed > 0);
    // A landed blow carries its physical before the reduction (FUN_0057c1e0's absorbs take from it first, event 0xb).
    assert(std::ranges::any_of(struck.player_blows, [](const auto& blow) { return blow.first.hit && blow.first.raw >= 0; }));
    struck.player_blows.clear();

    // A NextHit row puts justhit on the struck player (FUN_005adb00) and passes them by till it ends.
    static constexpr int kPasses[] = { 7, 10, 14, 17, 18, 21, 22, 26, 29, 36, 48 };
    const auto next_hit_row = std::ranges::find_if(data->missiles, [](const auto& row) {
        return row.second.next_hit && row.second.next_delay > 0 && row.second.srv_do != 5 && !std::ranges::contains(kPasses, row.second.hit_func);
    });
    assert(next_hit_row != data->missiles.end());
    Missile next_hit;
    next_hit.info = &next_hit_row->second;
    next_hit.skill = -1;
    next_hit.min = next_hit.max = 5;
    next_hit.attack_rating = 100000;
    (void)world.fight.player_missile_hits(next_hit, struck, 1000);
    const auto until = struck.just_hit_until;
    assert(until >= 1000 + 40);
    const auto blows = struck.player_blows.size();
    const bool hit_again = world.fight.player_missile_hits(next_hit, struck, 1040);
    assert(!hit_again && struck.player_blows.size() == blows && struck.just_hit_until == until);
    struck.player_blows.clear();

    // An exploding arrow (hit function 4) that strikes a player goes off there, as at a monster (its burst).
    const auto exploding = data->missiles.find("explodingarrow");
    const auto exploding_skill = data->skills.by_name.find("Exploding Arrow");
    assert(exploding != data->missiles.end() && exploding->second.hit_func == 4 && exploding_skill != data->skills.by_name.end());
    Missile arrow;
    arrow.info = &exploding->second;
    arrow.skill = exploding_skill->second;
    arrow.level = 1;
    const bool arrow_hit = world.fight.player_missile_hits(arrow, struck, 2000);
    assert(arrow_hit && arrow.frame >= 0);
    struck.player_blows.clear();

    // A blow on a player keeps its record's total before the clamp (17 physical less 30 flat is -13, with 17 fire 4) and its
    // crush apart: FUN_005bffc0 takes the life itself. Bone Armor emptying the physical gives the 13 back (FUN_005c6370): 17.
    world.act_as(attacker);
    d2d::rules::Blow pvp_blow{ .hit = true, .damage = 14, .phys_fine = -(13 << 8), .phys_raw_fine = 17 << 8, .crush_fine = 10 << 8, .elemental = true };
    pvp_blow.sum = 4 << 8;
    const bool pvp_landed = world.fight.land_on_player(struck, pvp_blow);
    assert(pvp_landed && struck.player_blows.size() == 1);
    const auto pvp_taken = struck.player_blows.front().first;
    assert(pvp_taken.damage == 4 && pvp_taken.crush_fine == 10 << 8 && pvp_taken.sum && *pvp_taken.sum == 4 << 8);
    Foe bone_side;
    bone_side.fighter.dr_flat = 30;
    bone_side.take(pvp_taken);
    assert(bone_side.crush_fine == 10 << 8 && bone_side.damage == 4);
    int bone_pool = 17 << 8;
    const int bone_took = d2d::rules::absorb_blows(bone_side.blows, bone_pool, false);
    assert(bone_took == 17 << 8 && bone_side.blows.front().damage == 17);
    // The frame takes the crush off the life with the record: 100 less 10 less 4.
    world.act_as(struck);
    struck.character.stats.values[d2d::d2s::kLife] = 100 << 8;
    std::array<Foe, 2> crush_side{};
    world.fight.hurt_side(crush_side, 1500);
    assert(!world.fight.dead() && struck.character.stats.values[d2d::d2s::kLife] == 86 << 8);

    // The frame takes it: under a point of life, the struck player dies with the attacker as the killer.
    world.act_as(struck);
    struck.character.stats.values[d2d::d2s::kLife] = 1;
    struck.player_blows.assign(1, { d2d::rules::Taken{ .hit = true, .damage = 5, .physical = 5 }, attacker.id });
    std::array<Foe, 2> side{};
    world.fight.hurt_side(side, 2000);
    assert(world.fight.dead());
    assert(struck.killer.kind == 0 && struck.killer.id == attacker.id);
    assert(world.killer_name(struck.killer) == "Striker");

    // FUN_005357d0 killed by a player: the loss drops (owned by the struck player), the rest of the purse stays.
    struck.character.stats.values[d2d::d2s::kGold] = 1000;
    struck.character.stats.values[d2d::d2s::kGoldBank] = 0;
    const auto ground_before = world.loot.ground.size();
    world.death_penalty(2000);
    const auto level = struck.character.stats.get(d2d::d2s::kLevel);
    const auto lost = std::min<std::int64_t>(level, 20) * 1000 / 100;
    assert(struck.gold_lost == lost);
    assert(struck.character.stats.values[d2d::d2s::kGold] == 1000 - lost);
    assert(world.loot.ground.size() == ground_before + 1 && world.loot.ground.back().gold == int(lost));
    // Killed by a monster: what's left after the loss drops, the purse empties.
    struck.killer = { 1, 4242 };
    struck.character.stats.values[d2d::d2s::kGold] = 1000;
    world.death_penalty(2000);
    assert(struck.character.stats.values[d2d::d2s::kGold] == 0);
    assert(world.loot.ground.back().gold == int(1000 - lost));
    // A PvP death's purse with 16 corpses already: FUN_0057f540 zeroes the gold before its drop, which refuses it (bugs.md 121).
    struck.character.stats.values[d2d::d2s::kGold] = 500;
    struck.corpses.resize(16);
    const auto ground_count = world.loot.ground.size();
    world.make_corpse(2000);
    assert(struck.character.stats.values[d2d::d2s::kGold] == 0 && struck.corpses.size() == 16);
    assert(std::ranges::none_of(world.loot.ground.begin() + std::ptrdiff_t(ground_count), world.loot.ground.end(), [](const auto& ground) { return ground.gold > 0; }));
    // Shift held at a hostile player out of reach: Attack swings where the attacker stands, nothing walks; without it
    // the attacker walks up. A fresh move drops the attack.
    // Out of town (Attack isn't used in town): the Blood Moor, the struck player up again.
    world.act_as(attacker);
    const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
    assert(moor);
    const auto [moor_x, moor_y] = moor->nearest_free(float(moor->ds1.width()) / 2, float(moor->ds1.height()) / 2);
    world.arrive(moor, moor_x, moor_y, "a test");
    struck.pmode = -1;
    // A Fire Ball going off where it is out of town (hit function 1, no unit struck): its walk (FUN_0056bad0 -> FUN_0056b7e0,
    // filter 0x8583) takes the hostile player within its calc1 subtiles, not one outside it, not its caster.
    const auto fireball = data->missiles.find("fireball");
    const auto fireball_skill = data->skills.by_name.find("Fire Ball");
    assert(fireball != data->missiles.end() && fireball->second.hit_func == 1 && fireball_skill != data->skills.by_name.end());
    const auto burst_on = [&](float off_x) {
        Missile ball;
        ball.info = &fireball->second;
        ball.skill = fireball_skill->second;
        ball.level = 1;
        ball.caster = attacker.id;
        ball.x = struck.player.x + off_x;
        ball.y = struck.player.y;
        struck.player_blows.clear();
        attacker.player_blows.clear();
        world.fight.burst(ball, 2500);
        assert(ball.frame >= 0 && attacker.player_blows.empty());
        return struck.player_blows.size();
    };
    assert(burst_on(0.2f) == 1);
    assert(burst_on(3.f) == 0);                                        // 15 subtiles: past Fire Ball's level-1 radius
    // Striking the player itself it only goes off: one blow, the area's, not a direct one too.
    {
        Missile ball;
        ball.info = &fireball->second;
        ball.skill = fireball_skill->second;
        ball.level = 1;
        ball.caster = attacker.id;
        ball.x = struck.player.x;
        ball.y = struck.player.y;
        struck.player_blows.clear();
        const bool ended = world.fight.player_missile_hits(ball, struck, 2600);
        assert(ended && ball.frame >= 0 && struck.player_blows.size() == 1);
    }
    struck.player_blows.clear();

    struck.player.x = attacker.player.x + 6.f;
    struck.player.y = attacker.player.y;
    attacker.pmode = -1;
    world.apply(cmd::UseSkill{ .skill = 0, .x = struck.player.x, .y = struck.player.y, .unit = struck.id, .left = true, .unit_type = 0 }, 3000);
    assert(attacker.attack_player == struck.id && attacker.player.walking);
    world.apply(cmd::Move{ attacker.player.x + 1.f, attacker.player.y, true }, 3000);
    assert(attacker.attack_player == -1);
    attacker.player.walking = false;
    attacker.player.path.clear();
    world.apply(cmd::UseSkill{ .skill = 0, .x = struck.player.x, .y = struck.player.y, .unit = struck.id, .left = true, .stand = true, .unit_type = 0 }, 3000);
    assert(attacker.attack_player == -1 && !attacker.player.walking);
    std::printf("pvp world: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pvp_world: %s\n", error.what());
    return 1;
}
