// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The waypoint's and the Cube's panels are interactions, so a player with one up is busy (FUN_00535060):
// FUN_00584e30 sets the waypoint's and opens no panel for a busy player, C->S 0x49 ends it (FUN_0054c5d0,
// FUN_00584f60; level 0 too, the panel shut); FUN_005bf0c0 sets the Cube's, ending the stash's and refusing
// any other, and its close button ends it (FUN_00566ae0). A death ends each (FUN_005350f0, FUN_00567330).
// Made-up data; the waypoint's operate and the death need the game's MPQs.
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <protocol.hpp>
#include <test_data.hpp>
#include <world.hpp>
#include <world/events.hpp>
#include <world/order.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <optional>
#include <variant>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

// The Cube's and the waypoint's flags through the commands.
void commands() {
    d2d::test::TestData test;
    World world(&test.data, -1, -1);
    auto& player = *world.players.front();
    world.act_as(player);
    auto& box = player.character.items.emplace_back();
    box.code = "box";
    box.id = 1;
    box.location = d2d::d2s::item_location::kStored;
    box.panel = d2d::d2s::item_panel::kInventory;
    constexpr std::uint32_t now = 1000;

    assert(!world.player_busy(player));
    world.apply(cmd::UseItem{ 1 }, now);
    assert(player.cube_open && world.player_busy(player));
    world.apply(cmd::CloseStorage{ false }, now);                // the stash's button leaves the Cube's
    assert(player.cube_open);
    world.apply(cmd::CloseStorage{ true }, now);
    assert(!player.cube_open && !world.player_busy(player));

    player.storage_open = true;                                  // opened from the stash: that one ends
    world.apply(cmd::UseItem{ 1 }, now);
    assert(player.cube_open && !player.storage_open);
    world.apply(cmd::CloseStorage{ true }, now);

    player.waypoint_open = true;                                 // busy otherwise: no Cube
    world.apply(cmd::UseItem{ 1 }, now);
    assert(!player.cube_open && world.player_busy(player));
    world.apply(cmd::Waypoint{ 0, 0 }, now);                     // the panel shut
    assert(!player.waypoint_open && !world.player_busy(player));
}

// Operating the Rogue Encampment's waypoint: the panel and the interaction, neither for a busy player.
bool operate(const GameData& data) {
    for (const bool busy : { false, true }) {
        World world(&data, -1, -1);
        const auto* town = data.level(d2d::rules::level_ids::kRogueEncampment);
        assert(town);
        const auto found = std::ranges::find(town->npcs, d2d::rules::operate_fn::kWaypoint, &Npc::operate_fn);
        assert(found != town->npcs.end());
        const auto [at_x, at_y] = town->nearest_free(found->x, found->y + 0.6f);
        world.arrive(town, at_x, at_y, "a test");
        auto& player = *world.players.front();
        player.cube_open = busy;
        const Order touch{ player.id, cmd::Interact{ int(found - town->npcs.begin()) } };
        std::vector<Order> orders{ touch };
        bool opened = false;
        for (std::uint32_t frame = 1; frame <= 200; ++frame) {
            world.tick(orders, 1000 + frame * 40, 1000 + (frame - 1) * 40);
            orders.clear();
            for (const auto& event : player.events)
                if (const auto* open = std::get_if<ev::OpenUI>(&event); open && open->kind == ev::OpenUI::waypoint) opened = true;
            // A first touch only lights an unlit one: touch again.
            if (frame == 100 && !opened) orders.push_back(touch);
        }
        if (opened == busy || player.waypoint_open == busy) return false;
    }
    return true;
}

// A death ends every panel's interaction.
bool death(const GameData& data) {
    World world(&data, -1, -1);
    const auto* moor = data.level(d2d::rules::level_ids::kBloodMoor);
    assert(moor);
    const auto [at_x, at_y] = moor->nearest_free(float(moor->ds1.width()) / 2, float(moor->ds1.height()) / 2);
    world.arrive(moor, at_x, at_y, "a test");
    auto& player = *world.players.front();
    player.storage_open = player.waypoint_open = player.cube_open = true;
    world.fight.die(1000);
    world.tick({}, 1040, 1000);
    return !player.storage_open && !player.waypoint_open && !player.cube_open;
}

}   // namespace

// Each panel's interaction is kept and ended as game.exe does.
int main() try {
    commands();
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP (the operate and the death): no d2data.mpq (D2_MPQ_DIR)"); return 0; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data) { std::puts("FAIL: load_game_data failed"); return 1; }
    if (!data->patched) { std::puts("SKIP (the operate and the death): needs the 1.14d data (D2_PATCH_INSTALLER)"); return 0; }
    if (!operate(*data)) { std::puts("FAIL: the waypoint's operate"); return 1; }
    if (!death(*data)) { std::puts("FAIL: a death"); return 1; }
    std::puts("OK: the waypoint's and the Cube's interactions");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_panel_interactions: %s\n", error.what());
    return 1;
}
