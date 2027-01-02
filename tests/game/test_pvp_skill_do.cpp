// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A player's skill at a hostile player runs its own do, as at a monster (Fight::hit_player): a do-2
// skill's record is built at the start keyed by the player's unit type 0 (FUN_0057dbf0) and taken by
// the do (FUN_0056f1f0 -> FUN_0057d690); Frenzy's landed hit sets the flag its next do stacks the state
// on (FUN_005d8b10, FUN_005d8c70). The
// struck player's gear absorb takes its share of each element field after the resistance (FUN_0057c1e0
// -> FUN_0057bf10) and gives it back as life (FUN_0057a980); a knockback blow (result flag 8) knocks
// them back from the attacker (FUN_0057cee0).
// Needs the game data.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <hit_records.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <player_relations.hpp>
#include <points.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>
#include <vector>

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

// The attacker's swings at `struck` until one lands; the blows it left in their frame.
auto land_one(World& world, World::Player& attacker, World::Player& struck, std::uint32_t now_ms) -> bool {
    for (int swing = 0; swing < 200; ++swing) {
        world.act_as(attacker);
        attacker.player_combat.ar_base = 100000;
        attacker.attack_player = struck.id;
        world.fight.hit(now_ms);
        if (std::ranges::any_of(struck.player_blows, [](const auto& blow) { return blow.taken.hit; })) return true;
        struck.player_blows.clear();
    }
    return false;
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
    world.act_as(attacker);
    attacker.relations.add(attacker.id, struck.id, false);
    struck.relations.add(struck.id, attacker.id, false);
    attacker.relations.set(attacker.id, struck.id, d2d::rules::kRelationHostile, true);
    assert(world.fight.may_strike(struck));

    // Bash (start 32, do 2) at a player: its start keeps a record for unit type 0 and the player's id; the do takes it.
    const auto bash = data->skills.by_name.find("Bash");
    assert(bash != data->skills.by_name.end() && data->skills.get(bash->second)->srvdofunc == ServerDoFunction::kResolveHit);
    attacker.attack_mon = -1;
    attacker.attack_player = struck.id;
    attacker.attack_skill = bash->second;
    attacker.character.stats.values[d2d::d2s::kMana] = 100 << 8;
    world.fight.skill_level = [](int) { return 1; };
    const bool started = world.fight.start_swing(1000);
    assert(started && attacker.swing_skill == bash->second);
    const d2d::rules::UnitKey at_struck{ 0, struck.id };
    assert(attacker.hit_records.find(world.fight.player_key(), at_struck));
    world.fight.hit(1000);
    assert(!attacker.hit_records.find(world.fight.player_key(), at_struck));
    struck.player_blows.clear();

    // Frenzy's blow at a player: a landed hit sets the skill node's flag (FUN_005d8b10), as at a monster; the state
    // goes on at the next do (FUN_005d8c70, test_frenzy_do), not with the blow.
    const auto frenzy = data->skills.by_name.find("Frenzy");
    assert(frenzy != data->skills.by_name.end());
    attacker.swing_skill = frenzy->second;
    attacker.self_states.clear();
    const bool frenzy_landed = land_one(world, attacker, struck, 2000);
    assert(frenzy_landed && attacker.frenzy_landed);
    assert(std::ranges::none_of(attacker.self_states, [&](const auto& state) { return state.skill == frenzy->second; }));
    struck.player_blows.clear();

    // Fire on a player with 40 % fire absorb: the field paired at 17 % takes the absorb after the resistance; what it
    // took is in the record and comes back as life before the record's total goes off.
    attacker.swing_skill = 0;
    world.act_as(struck);
    struck.player_combat.res = { 0, 0, 0, 0 };
    struck.player_combat.mdr = 0;
    struck.player_combat.absorb_pct = { 40, 0, 0, 0, 0 };
    world.act_as(attacker);
    attacker.player_combat.elem[0] = { 1000, 1000 };
    attacker.player_combat.phys_lo = attacker.player_combat.phys_hi = 0;
    const bool fire_landed = land_one(world, attacker, struck, 3000);
    assert(fire_landed);
    const auto& fire = struck.player_blows.back().taken;
    const int field = d2d::rules::mul_div(1000 << 8, 17, 100);
    assert(fire.element_raw[0] == field >> 8 && fire.element_took[0] == d2d::rules::mul_div(field, 40, 100));
    assert(fire.element_fine[0] == field - d2d::rules::mul_div(field, 40, 100));
    world.act_as(struck);
    struck.character.stats.values[d2d::d2s::kMaxLife] = 1000 << 8;
    struck.character.stats.values[d2d::d2s::kLife] = 100 << 8;
    std::array<Foe, 2> absorb_side{};
    absorb_side[0].fighter = struck.player_combat;
    const int fire_took = fire.element_took[0], fire_fine = fire.element_fine[0];   // hurt_side moves the records out
    world.fight.hurt_side(absorb_side, 3000);
    // 100 points, the absorbed share back first, then the record's total off.
    assert(struck.character.stats.values[d2d::d2s::kLife] == (100 << 8) + fire_took - fire_fine);

    // A knockback blow (the attacker's gear) knocks the struck player back from the attacker.
    world.act_as(attacker);
    attacker.player_combat.elem[0] = { 0, 0 };
    attacker.player_combat.phys_lo = attacker.player_combat.phys_hi = 256;
    attacker.player_combat.knockback = true;
    struck.player_blows.clear();
    const bool knock_landed = land_one(world, attacker, struck, 4000);
    assert(knock_landed && struck.player_blows.back().knocked_from);
    const auto [from_x, from_y] = *struck.player_blows.back().knocked_from;
    assert(from_x == float(attacker.player.x) && from_y == float(attacker.player.y));
    world.act_as(struck);
    struck.character.stats.values[d2d::d2s::kLife] = 100 << 8;
    struck.pmode = -1;
    std::array<Foe, 2> knock_side{};
    knock_side[0].fighter = struck.player_combat;
    world.fight.hurt_side(knock_side, 4000);
    assert(struck.knock && (*struck.knock)[2] > (*struck.knock)[0]);   // away from the attacker, east of it

    // A finisher released at a hostile player: its area hit (prg 38, FUN_005d3e80's walk) takes that player too.
    const auto fists = data->skills.by_name.find("Fists of Fire");
    assert(fists != data->skills.by_name.end());
    const auto& fists_row = *data->skills.get(fists->second);
    assert(std::ranges::contains(fists_row.prgfunc, ServerDoFunction::kReleaseAreaHit));
    Level moor = *data->level(d2d::rules::level_ids::kBloodMoor);   // out of town: the walk's filter (0x583) takes none there
    world.level = &moor;
    world.fight.enter(&moor);
    world.act_as(attacker);
    struck.player_blows.clear();
    std::vector<Fight::Charge> held{ Fight::Charge{ .skill = fists->second, .level = 10, .count = 3 } };
    d2d::rules::Rng release_seed{ 5 };
    world.fight.release(held, struck.player.x, struck.player.y, 5000, false, release_seed);
    assert(held.empty() && !struck.player_blows.empty());

    // A Stun's or Smite's blow (EType stun) stuns the struck player as a monster's Smite does (FUN_0057aae0, state 21).
    world.act_as(attacker);
    struck.player_blows.clear();
    const bool stun_landed = world.fight.land_on_player(struck, d2d::rules::Blow{ .hit = true, .damage = 1, .stun_ticks = 20 });
    assert(stun_landed && struck.player_blows.back().stun_ticks == 20);
    world.act_as(struck);
    struck.character.stats.values[d2d::d2s::kLife] = 100 << 8;
    struck.stunned = 0;
    std::array<Foe, 2> stun_side{};
    stun_side[0].fighter = struck.player_combat;
    world.fight.hurt_side(stun_side, 6000);
    assert(struck.stunned == 6000 + 20 * 40);

    // Whirlwind's pass (FUN_005d9580) strikes a hostile player within 5 subtiles when no monster is about
    // (FUN_0056bd10's walk, whole subtiles round the whirler: tools/emu/whirlwind_reach.py); 8 away it finds none.
    const auto whirlwind = data->skills.by_name.find("Whirlwind");
    assert(whirlwind != data->skills.by_name.end());
    world.act_as(attacker);
    world.fight.monsters.clear();
    attacker.player_combat.ar_base = 100000;
    attacker.player_combat.knockback = false;
    attacker.swing_skill = whirlwind->second;
    for (const int away : { 8, 3 }) {
        struck.player.x = Fine::centre(attacker.player.x.subtile() + away);
        struck.player.y = attacker.player.y;
        struck.player_blows.clear();
        attacker.attack_mon = -1;
        attacker.attack_player = struck.id;
        attacker.whirl_begun = false;
        attacker.whirl_next = 0;
        world.fight.move_event(*data->skills.get(whirlwind->second), 7000);
        assert(attacker.attack_player == struck.id && struck.player_blows.empty() == (away > 5));
    }

    // Lightning Strike's bolt (do 14, FUN_0056bd10's walk) hops to a hostile player when no monster is near; back
    // at the one it was struck from when they're alone (0x56bce1).
    const auto lightning_strike = data->skills.by_name.find("Lightning Strike");
    assert(lightning_strike != data->skills.by_name.end());
    const auto& strike_row = *data->skills.get(lightning_strike->second);
    world.act_as(attacker);
    world.fight.pending.clear();
    UnitState beside = struck.player;
    beside.x = struck.player.x + 0.2f;
    world.fight.strike_bolts(strike_row, beside, -1, 8000);
    assert(world.fight.pending.size() == 1);
    world.fight.pending.clear();
    world.fight.strike_bolts(strike_row, struck.player, -2 - 2 * struck.id, 8000);
    assert(world.fight.pending.size() == 1);

    // Charge at a hostile player runs until FUN_00622c40(charger, player, 0) has them in reach and turns to its
    // attack there (FUN_005cf900 0x5cf9c5): never stuck short of it, running in place.
    const auto charge = data->skills.by_name.find("Charge");
    assert(charge != data->skills.by_name.end());
    world.act_as(attacker);
    struck.player.x = attacker.player.x + 3.f;
    struck.player.y = attacker.player.y;
    struck.player.walking = false;
    attacker.attack_mon = -1;
    attacker.attack_player = struck.id;
    attacker.attack_skill = charge->second;
    attacker.character.stats.values[d2d::d2s::kMana] = 100 << 8;
    const bool charging = world.fight.start_swing(9000);
    assert(charging && attacker.swing_skill == charge->second && attacker.smove.active);
    bool turned = false;
    for (std::uint32_t at = 9040; at < 9000 + 200 * 40 && !turned; at += 40) {
        world.fight.skill_step(at, 0.04f);
        while (attacker.charge_next_do != 0 && at >= attacker.charge_next_do) world.fight.charge_do(attacker.charge_next_do, false);   // a do a frame
        turned = !attacker.smove.active;
    }
    assert(turned && world.fight.melee_reach_to(struck, false, false));
    std::printf("pvp skill do ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pvp_skill_do: %s\n", error.what());
    return 1;
}
