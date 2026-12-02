// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A player striking a hostile player in a hosted World: FUN_00554200 makes two players foes by the
// attacker's relation bit 8 (Fight::may_strike), the swing's blow (Fight::hit_player, FUN_0057c060's
// 17 %) lands in the struck player's frame (Hero::player_blows, Fight::hurt_side) with the attacker
// as the striker, so the death names them (killer kind 0, FUN_0054d8a0). Needs the game data.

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

#include <array>
#include <cassert>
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

    std::printf("pvp world: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pvp_world: %s\n", error.what());
    return 1;
}
