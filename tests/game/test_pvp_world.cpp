// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A player striking a hostile player in a hosted World: FUN_00554200 makes two players foes by the
// attacker's relation bit 8 (Fight::may_strike), the swing's blow (Fight::hit_player, FUN_0057c060's
// 17 %) lands in the struck player's frame (Hero::player_blows, Fight::hurt_side) with the attacker
// as the striker, so the death names them (killer kind 0, FUN_0054d8a0) and FUN_005357d0's PvP
// branch drops the loss itself and leaves the rest of the purse (World::death_penalty), which 16
// corpses already then lose (bugs.md 121). Needs the game data.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <player_relations.hpp>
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
    std::printf("pvp world: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pvp_world: %s\n", error.what());
    return 1;
}
