// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A town portal pair closes (FUN_00535430, a new read's old pair): both ends
// are freed (FUN_00555600), so a walk queued to either loses its target
// (LAB_00481697); a walk to another pair's portal is kept. And which
// object each of the game's own portals is.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <player_relations.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>

namespace fs = std::filesystem;
using namespace d2d::game;

// The game's permanent pairs are object 60 (PP, red): the Cairn Stones'
// (FUN_005a9930), the Sanctuary's (FUN_0056d130), Anya's (FUN_0058af90) and
// the Cow Portal (FUN_00594140), Act 5's preset red portals and their twins (FUN_0054fe70, FUN_0056cf40);
// [6] is object 100; the rest town portals (59).
static_assert(World::portal_object(2) == 60 && World::portal_object(5) == 60 && World::portal_object(8) == 60 && World::portal_object(11) == 60);
static_assert(World::portal_object(World::kHellPortals) == 60 && World::portal_object(World::kGamePortals - 1) == 60);
static_assert(World::portal_object(6) == 100 && World::portal_object(0) == 59 && World::portal_object(World::kGibbetPortal) == 59
              && World::portal_object(World::kGamePortals) == 59);

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    assert(data->town_portal.code == "TP" && data->red_portal.code == "PP");

    d2d::rules::Rng rng(7);
    constexpr int kSorceress = 1;
    auto made = new_character(*data, kSorceress, "Headless", false, true, rng);
    Character character;
    character.character_class = kSorceress;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);

    World world(&*data, -1, -1);
    world.enter(character);
    auto& walker = *world.actor;
    const std::size_t pair = walker.portal_pair;
    for (const std::size_t end : { pair, pair + 1 }) {
        walker.take_portal = int(end);
        world.close_portal_pair(pair);
        assert(walker.take_portal == -1);
    }
    walker.take_portal = int(pair + 2);
    world.close_portal_pair(pair);
    assert(walker.take_portal == int(pair + 2));
    auto& partner = world.add_player();
    assert(partner.portal_pair > World::kGamePortals && partner.portal_pair % 2 == 0);
    assert(World::portal_object(partner.portal_pair) == 59);

    // Who a portal takes (0x58488f..0x58493d): its owner, their party, no one else; only the owner while anyone's
    // hostile; no one for 5 seconds after declaring it.
    constexpr std::uint32_t kNow = 100000;
    world.act_as(walker);
    assert(world.portal_lets_in(walker.portal_pair, kNow) && !world.portal_lets_in(partner.portal_pair, kNow));
    walker.party = partner.party = 3;
    assert(world.portal_lets_in(partner.portal_pair + 1, kNow));
    walker.relations.add(walker.id, partner.id, true);
    walker.relations.set(walker.id, partner.id, d2d::rules::kRelationHostile, true);
    assert(world.portal_lets_in(walker.portal_pair, kNow) && !world.portal_lets_in(partner.portal_pair, kNow));
    walker.declare_hostile(kNow - 4999);
    assert(!world.portal_lets_in(walker.portal_pair, kNow) && world.portal_lets_in(walker.portal_pair, kNow + 1));

    // Out of a town portal, a click on one only walks to it for 75 frames (state 0x66, FUN_00461890); a red one's taken.
    world.portal[walker.portal_pair] = { world.level, walker.player.x + 1, walker.player.y, 0 };
    world.portal[2] = { world.level, walker.player.x + 1, walker.player.y, 0 };
    walker.just_portaled_until = kNow + 75 * kTickMs;
    const auto clicked = [&](std::size_t end, std::uint32_t now_ms) {
        walker.take_portal = -1;
        world.apply(cmd::Interact{ -2000 - int(end) }, now_ms);
        return walker.take_portal;
    };
    assert(clicked(walker.portal_pair, kNow + 74 * kTickMs) == -1 && clicked(walker.portal_pair, kNow + 75 * kTickMs) == int(walker.portal_pair));
    assert(clicked(2, kNow) == 2);

    // The dead aren't counted in the game's players (FUN_00535760).
    walker.character.stats.values[d2d::d2s::kLife] = partner.character.stats.values[d2d::d2s::kLife] = 256;
    assert(world.fight.game_players() == 2);
    partner.character.stats.values[d2d::d2s::kLife] = 0;
    assert(world.fight.game_players() == 1);
    std::printf("OK: a closed pair drops a walk to either end, keeps another pair's\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
