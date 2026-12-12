// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A landed blow's striker's gear events (FUN_0057c6c0's event 5 / 6): item_freeze (stat 134, FUN_005bfc60)
// freezes or chills the struck monster, item_howl (112, FUN_005bfa10) sends one that's no champion, unique or
// superunique running under Terror (skill 77) for 0x14 frames (FUN_005ddd00). A miss does neither, nor a blow
// that raises no event 5 / 6 (Blow::striker_events: player_blow's, not a fan's side). Needs the game data; SKIPs
// without it.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <uniques.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <stdexcept>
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
    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(data, d2d::d2s::kBarbarian, "Korg", true, true, rng);
    character.name = "Korg";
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
    const auto victim = [&](d2d::rules::Boss boss) -> Monster& {
        fight.monsters.clear();
        auto& monster = fight.monsters.emplace_back();
        monster.type = data.monsters.row("zombie1");
        if (monster.type < 0) throw std::invalid_argument("no MonStats row zombie1");
        monster.npc = data.mon_npc[std::size_t(monster.type)];
        monster.id = 9100;
        monster.boss = boss;
        monster.stats.level = 1;
        monster.hit_points = monster.stats.hit_points = 500;
        monster.unit.x = actor->player.x + 1; monster.unit.y = actor->player.y + 1;
        set_mode(data, monster, "NU", now);
        return monster;
    };
    d2d::rules::Blow blow{ .hit = true };
    blow.striker_events = true;                    // player_blow's
    blow.item_freeze = 100;                        // a chance held to 100: always
    blow.item_howl = 128;                          // out of 128: always

    auto& plain = victim(d2d::rules::Boss::none);
    fight.land(0, blow, true, now, fight.player_foe_id());
    assert(plain.frozen_until > now || plain.chill_until > now);
    assert(plain.curse.skill == 77 && plain.curse.until == now + 0x14 * 40);

    auto& champion = victim(d2d::rules::Boss::champion);
    fight.land(0, blow, true, now, fight.player_foe_id());
    assert(champion.curse.skill != 77);            // no run for a champion (FUN_005a0180 mask 0xc)
    assert(champion.frozen_until > now || champion.chill_until > now);

    auto& missed = victim(d2d::rules::Boss::none);
    auto miss = blow;
    miss.hit = false;
    fight.land(0, miss, true, now, fight.player_foe_id());
    assert(missed.curse.skill != 77 && missed.frozen_until <= now && missed.chill_until <= now);
    auto quiet = blow;
    quiet.striker_events = false;
    auto& unraised = victim(d2d::rules::Boss::none);
    fight.land(0, quiet, true, now, fight.player_foe_id());
    assert(unraised.curse.skill != 77 && unraised.frozen_until <= now && unraised.chill_until <= now);
    std::puts("OK: item_freeze and item_howl on a landed blow (FUN_005bfc60, FUN_005bfa10)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_item_hit_events: %s\n", error.what());
    return 1;
}
