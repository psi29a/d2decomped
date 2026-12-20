// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Diablo's fire wall (DiabWall, srvdofunc 102): each diabwallmaker (missile do 12, FUN_005aeca0, as do 6's
// FUN_005ae680) lays a diabwall standing on each subtile its flight enters, at its skill and level, for the diabwall's
// Range (36 frames); one whose owner is gone lays none. Needs the 1.14d game data.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng rng{ 7 };
    auto made = new_character(*data, d2d::d2s::kSorceress, "Walls", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kSorceress;
    character.name = "Walls";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world.level = &open;
    world.fight.enter(&open);
    std::uint32_t now = 40000;
    world.tick({}, now, now - 40);
    world.fight.monsters.clear();
    const auto& maker_row = data->missiles.at("diabwallmaker");
    const auto& wall_row = data->missiles.at("diabwall");
    assert(maker_row.srv_do == 12 && maker_row.subs[0] == &wall_row);
    auto& actor = *world.actor;
    const int diab_wall = data->skills.get(data->skills.by_name.at("DiabWall"))->id;
    const auto fly = [&](int owner) {
        world.fight.missiles.clear();
        Missile maker{ &maker_row, actor.player.x + 1, actor.player.y + 2, 4.f, 0, 0, now, now + 30 * 40, {} };
        maker.owner = owner;
        maker.level = 3;
        maker.skill = diab_wall;
        world.fight.missiles.push_back(std::move(maker));
        std::vector<std::pair<int, int>> spots;
        for (int frame = 0; frame < 25; ++frame) {
            now += 40;
            world.tick({}, now, now - 40);
            for (const auto& missile : world.fight.missiles) {
                if (missile.info != &wall_row) continue;
                const std::pair spot{ int(std::floor(missile.x * 5)), int(std::floor(missile.y * 5)) };
                if (std::ranges::contains(spots, spot)) continue;
                spots.push_back(spot);
                assert(missile.velocity_x == 0 && missile.velocity_y == 0 && missile.level == 3 && missile.owner == owner && missile.skill == diab_wall);
                assert(missile.dies - missile.born == std::uint32_t(wall_row.range) * 40);
            }
        }
        return spots.size();
    };
    const auto laid = fly(5000);
    std::printf("diabwallmaker: %zu diabwalls along its flight\n", laid);
    assert(laid >= 5);
    assert(fly(-1) == 0);
    std::puts("OK: a diabwall on each subtile the maker enters, none without an owner (FUN_005aeca0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_diab_wall: %s\n", error.what());
    return 1;
}
