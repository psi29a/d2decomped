// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The kill event's item stats on the player (FUN_005a6920 raises event 9 on the killer): mana after kill
// (stat 138, FUN_005c0130) tops up mana by its points on any kill, heal after kill (stat 86, FUN_005c01d0) life
// on any kill, heal after demon kill (stat 139, FUN_005c0260) life on a demon's too, none past the maximum; each
// plays its overlay (0x98 / 0x97); rest in peace (stat 108, FUN_005c0770) keeps its victim's corpse from use. A kill that
// raises no event 9 on the player (a reflected record's, FUN_0057c6c0 0x57c949; a pet's) tops up nothing. Needs the game data; SKIPs without it.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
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
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <stdexcept>
#include <string>
#include <string_view>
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
    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(data, d2d::d2s::kNecromancer, "Reaver", true, true, rng);
    character.name = "Reaver";
    character.header = made.header;
    character.stats = made.stats;
    character.items = std::move(made.items);
    {
        const auto wand = std::ranges::find(character.items, std::string("wnd"), &d2d::d2s::Item::code);
        assert(wand != character.items.end());
        wand->props.push_back(d2d::d2s::ItemProp{ .stat = d2d::rules::kStatManaAfterKill, .value = 2 });
        wand->props.push_back(d2d::d2s::ItemProp{ .stat = d2d::rules::kStatManaAfterKill, .value = 3 });
        wand->props.push_back(d2d::d2s::ItemProp{ .stat = d2d::rules::kStatHealAfterDemonKill, .value = 7 });
        wand->props.push_back(d2d::d2s::ItemProp{ .stat = d2d::rules::kStatHealAfterKill, .value = 4 });
    }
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
    const auto kill = [&](std::string_view row, Fight::KillRecord record = Fight::KillRecord::no_record) {
        fight.monsters.clear();
        auto& victim = fight.monsters.emplace_back();
        victim.type = data.monsters.row(std::string(row));
        if (victim.type < 0) throw std::invalid_argument("no MonStats row");
        victim.npc = data.mon_npc[std::size_t(victim.type)];
        victim.id = 9100;
        victim.unit.x = actor->player.x + 2; victim.unit.y = actor->player.y + 2;
        victim.hit_points = 0;
        set_mode(data, victim, "DT", now);
        actor->one_shots.clear();
        fight.killed(0, now, true, record);
    };
    const auto shown = [&](int row) { return std::ranges::any_of(actor->one_shots, [&](const auto& shot) { return shot.row == row; }); };
    const std::int64_t max_mana = values[d2d::d2s::kMaxMana], max_life = values[d2d::d2s::kMaxLife];
    assert(!data.monsters.types[std::size_t(data.monsters.row("zombie1"))].demon);
    assert(data.monsters.types[std::size_t(data.monsters.row("fallen1"))].demon);

    // A zombie: 5 mana (both items' 2 + 3), 4 life (heal after kill alone).
    values[d2d::d2s::kMana] = 256;
    values[d2d::d2s::kLife] = 256;
    kill("zombie1");
    assert(values[d2d::d2s::kMana] == 256 + 5 * 256 && shown(0x98));
    assert(values[d2d::d2s::kLife] == 256 + 4 * 256 && shown(0x97));

    // A Fallen, a demon: both heals, 4 + 7 points.
    kill("fallen1");
    assert(values[d2d::d2s::kLife] == 256 + 15 * 256 && shown(0x97));

    // A kill that raises no event 9 on the player: nothing.
    values[d2d::d2s::kMana] = 256;
    values[d2d::d2s::kLife] = 256;
    kill("fallen1", Fight::KillRecord::none);
    assert(values[d2d::d2s::kMana] == 256 && values[d2d::d2s::kLife] == 256 && !shown(0x98) && !shown(0x97));

    // Near full: no further than the maximum; at it, nothing (no overlay either).
    values[d2d::d2s::kMana] = max_mana - 1;
    values[d2d::d2s::kLife] = max_life;
    kill("fallen1");
    assert(values[d2d::d2s::kMana] == max_mana && values[d2d::d2s::kLife] == max_life && shown(0x98) && !shown(0x97));
    // Slain monsters rest in peace (stat 108, FUN_005c0770): the body stays, for no one's use.
    assert(!fight.monsters[0].corpse_used);
    actor->character.items.front().props.push_back(d2d::d2s::ItemProp{ .stat = d2d::rules::kStatRestInPeace, .value = 1 });
    actor->character.items.front().location = d2d::d2s::item_location::kEquipped;
    actor->character.items.front().slot = d2d::d2s::body_location::kLeftArm;
    kill("fallen1");
    set_mode(data, fight.monsters[0], "DD", now);
    assert(fight.monsters[0].corpse_used && !fight.monsters[0].usable_corpse() && now + 100000 < fight.monsters[0].corpse_hide_at);
    std::puts("OK: mana after kill, heal after kill and after a demon's top up the killer (FUN_005c0130, FUN_005c01d0, FUN_005c0260)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_item_kill_events: %s\n", error.what());
    return 1;
}
