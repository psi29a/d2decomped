// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The struck player's event 1 / 2 (FUN_0057c6c0 0x57c7ed..0x57c7f3) on its gear's damage to mana (stat 114,
// FUN_005bfbb0): MulDiv(record total, value, 100) more mana up to the most, overlay 0x98; none for a record
// that raises no struck event (a missile with no weapon share, MissileInfo::weapon_share: FUN_0064b860 ->
// FUN_0064ac60 -> hit flag 0x20, 0x57c7b9). Needs the game data; SKIPs without it.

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
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <string>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded) { std::puts("SKIP: no game data"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;

    // The weapon share: an arrow takes its SrcDamage, a spell's bolt none.
    assert(data.missiles.at("arrow").weapon_share > 0);
    assert(data.missiles.at("firebolt").weapon_share == 0);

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
    auto& values = actor->character.stats.values;
    const std::uint32_t now = 100000;
    actor->psum[d2d::rules::kStatDamageToMana] = 30;
    const std::int64_t max_mana = values[d2d::d2s::kMaxMana];

    d2d::rules::StruckBlow melee;
    melee.damage = 10;
    values[d2d::d2s::kMana] = 256;
    fight.struck_events(melee, now);
    assert(values[d2d::d2s::kMana] == 256 + 10 * 256 * 30 / 100);
    assert(std::ranges::any_of(actor->one_shots, [](const auto& shot) { return shot.row == 0x98; }));

    // A record that raises no struck event: nothing.
    auto spell = melee;
    spell.struck_event = false;
    values[d2d::d2s::kMana] = 256;
    fight.struck_events(spell, now);
    assert(values[d2d::d2s::kMana] == 256);

    // At the most: nothing; just under it: up to it.
    values[d2d::d2s::kMana] = max_mana;
    fight.struck_events(melee, now);
    assert(values[d2d::d2s::kMana] == max_mana);
    values[d2d::d2s::kMana] = max_mana - 1;
    fight.struck_events(melee, now);
    assert(values[d2d::d2s::kMana] == max_mana);

    // Two 5-point records on 5 life: the first takes the life and raises its event; the player is then in death
    // mode and FUN_0057c6c0 drops the second at FUN_005541b0, so it gives no mana.
    values[d2d::d2s::kLife] = 5 << 8;
    values[d2d::d2s::kMana] = 256;
    std::array<Foe, 2> side{};
    for (int record = 0; record < 2; ++record) side[0].blows.emplace_back().damage = 5;
    side[0].damage = 10;
    fight.hurt_side(side, now + 40);
    assert(values[d2d::d2s::kMana] == 256 + 5 * 256 * 30 / 100);
    std::puts("OK: damage to mana on the struck player's event 1 / 2 (FUN_005bfbb0)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_item_struck_events: %s\n", error.what());
    return 1;
}
