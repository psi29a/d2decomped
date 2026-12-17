// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// GameData::river_objects: River1..3 (objects.txt 40..42) as the client's
// river rows draw them (drlg::river_rows, ClientSession::river_up).
#include <gamedata.hpp>
#include <gamedata_load.hpp>

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>

int main() try {
    namespace fs = std::filesystem;
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: the real tables (no d2data.mpq in %s)\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = d2d::game::load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data) { std::printf("FAIL: load_game_data failed\n"); return 1; }
    if (!data->patched) { std::printf("SKIP: the real tables need the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    const char* tokens[] = { "R1", "R2", "R3" };
    for (std::size_t kind = 0; kind < data->river_objects.size(); ++kind) {
        const auto& river = data->river_objects[kind];
        std::printf("%s: id %d mode %s frames %d delta %d sync %d\n", river.code.c_str(), river.object_id, river.mode.c_str(), river.frames[0], river.frame_delta[0], river.sync ? 1 : 0);
        assert(river.root == "objects" && river.code == tokens[kind] && river.object_id == 40 + int(kind));
        assert(river.mode == "NU" && river.frames[0] == 8 && river.frame_delta[0] == 128 && river.sync && river.selectable == 0);
    }
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
