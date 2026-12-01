// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game mpq
// A modded Experience.txt (a patch_d2.mpq made up here, above the real MPQs) with a text cell, a blank
// one and level rows far past the rest (one past long long) still loads: such a cell reads as 0, the far
// rows are skipped, a blank MaxLvl level keeps the default (its 0 would award no kill experience), and
// MaxLvl's ExpRatio 0 (no scaling) is kept.
// Its std::stoi threw out of finish_scene before the monsters loaded, and d2d then crashed on mon_bin
// (Sentry issue 164755631). Skips (D2D_TEST_SKIPPED) without the three MPQs or symlinks.
#include <StormLib.h>
#include <gamedata.hpp>
#include <gamedata_load.hpp>

#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>
#include <string_view>

namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    constexpr const char* mpqs[] = { "d2data.mpq", "d2exp.mpq", "d2char.mpq" };
    bool have_all = true;
    for (const char* name : mpqs) have_all = have_all && fs::exists(data_dir / name);
    if (!have_all) {
        std::printf("SKIP: needs d2data.mpq, d2exp.mpq and d2char.mpq (D2_MPQ_DIR)\n");
        return D2D_TEST_SKIPPED;
    }
    const auto scratch = fs::temp_directory_path() / ("d2d_test_experience_modded_" +
        std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    const bool made_scratch = fs::create_directory(scratch);
    assert(made_scratch);
    try {
        for (const char* name : mpqs)
            fs::create_symlink(fs::absolute(data_dir / name), scratch / name);
    } catch (const fs::filesystem_error& error) {
        fs::remove_all(scratch);
        std::printf("SKIP: no symlinks here (%s)\n", error.what());
        return D2D_TEST_SKIPPED;
    }
    {
        HANDLE archive = nullptr;
        const bool created = SFileCreateArchive((scratch / "patch_d2.mpq").string<TCHAR>().c_str(), MPQ_CREATE_ARCHIVE_V1, 16, &archive);
        assert(created);
        constexpr std::string_view modded = "Level\tAmazon\tExpRatio\r\n"
                                            "MaxLvl\t\t0\r\n"
                                            "0\t0\t1024\r\n"
                                            "1\t500\t1024\r\n"
                                            "2\tlots\t\r\n"
                                            "99999\t1\t1\r\n"
                                            "9999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999\t1\t1\r\n";
        HANDLE file = nullptr;
        const bool opened = SFileCreateFile(archive, R"(data\global\excel\Experience.txt)", 0, DWORD(modded.size()), 0, 0, &file);
        assert(opened);
        const bool written = SFileWriteFile(file, modded.data(), DWORD(modded.size()), 0);
        assert(written);
        const bool finished = SFileFinishFile(file);
        assert(finished);
        const bool closed = SFileCloseArchive(archive);
        assert(closed);
    }
    bool ok = false;
    {
        auto data = d2d::game::open_game_data(scratch, {});
        if (!data) std::printf("FAIL: open_game_data failed\n");
        else {
            d2d::game::load_game_tables(*data, data->mpqs);   // threw std::invalid_argument on "lots"
            ok = data->max_level == 99 && data->exp_ratio_shift == 0 && data->exp_next.size() == 3 && data->exp_next[1] == 500
                 && data->exp_next[2] == 0 && data->exp_ratio[2] == 0;
            if (!ok) std::printf("FAIL: max_level %d, %zu exp_next rows\n", data->max_level, data->exp_next.size());
        }
    }
    fs::remove_all(scratch);
    if (ok) std::puts("test_experience_modded: ok (a text or blank cell reads 0, the far row is skipped, a blank MaxLvl keeps 99, its ExpRatio 0 stays)");
    return ok ? 0 : 1;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
