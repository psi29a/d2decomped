// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Every Missiles.txt row d2d lays is loaded, the ones game.exe names only in its code included (the Countess's
// towermist, the bosses' deaths', a curse's centre), and with each the rows it names in any column or by number.

#include <gamedata.hpp>
#include <gamedata_load.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    const char* mpqs = std::getenv("D2_MPQ_DIR");
    if (!mpqs || !fs::exists(fs::path(mpqs) / "d2data.mpq")) { std::puts("SKIP: set D2_MPQ_DIR"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = load_game_data(mpqs, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    for (const char* name : { "cursecenter", "towermist", "towermisttrail", "towerchestspawner", "brdeathcontrol", "brdeathlightningbolt", "brdeathlightninghit",
                              "brdeathsmokes1", "brdeathspirits1", "durieldeathcontrol", "durieldeathrock", "mephistodonotdraw", "corpseexplosion", "bigblood1", "bigblood2",
                              "poisonpuff", "firesmall", "firemedium", "blizzardexplode2", "fistsoffireexplode", "armageddonexplosion" })
        assert(data->missiles.contains(name));
    // Do 36's two rows and hit 19's three (blizzardexplode1..3) are found by number.
    assert(data->missiles.at("durieldeathcontrol").clt_rows.size() == 2 && data->missiles.at("blizzard1").clt_rows.size() == 3);
    for (const auto& [name, row] : data->missiles) {
        const auto found = [](const std::string& named, const GameData::MissileInfo* into) { return named.empty() || into != nullptr; };
        assert(found(row.clt_sub, row.clt_sub_info) && found(row.clt_sub2, row.clt_sub2_info) && found(row.clt_sub3, row.clt_sub3_info));
        assert(found(row.hit_sub, row.hit_sub_info) && found(row.explosion_name, row.explosion));
        assert(std::ranges::none_of(row.clt_rows, [](const auto* numbered) { return numbered == nullptr; }));
    }
    std::printf("OK: %zu missile rows, each with the rows it names\n", data->missiles.size());
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_missile_rows_loaded: %s\n", error.what());
    return 1;
}
