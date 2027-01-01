// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Levels that name the same DT1 hold one copy of it, which goes when the last of them does.

#include <dt1.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <tile_files.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>

namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = d2d::game::load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);

    const auto* moor = data->level(2);
    const auto* plains = data->level(3);
    assert(moor && plains && moor->type == plains->type && !moor->dt1s.empty());
    assert(moor->dt1s.size() == plains->dt1s.size());
    for (const auto& archive : moor->dt1s) assert(std::ranges::contains(plains->dt1s, archive));

    d2d::game::TileFiles files(d2d::dt1::Pixels::skip);
    auto first = files.get(data->mpqs, R"(data\global\tiles\Act1\Outdoors\Blank.dt1)");
    assert(first && first == files.get(data->mpqs, R"(DATA\GLOBAL\TILES\ACT1\OUTDOORS\BLANK.DT1)"));
    const std::weak_ptr<const d2d::dt1::Archive> freed = first;
    first.reset();
    assert(freed.expired());
    assert(!files.get(data->mpqs, R"(data\global\tiles\no_such.dt1)"));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_shared_tiles: %s\n", error.what());
    return 1;
}
