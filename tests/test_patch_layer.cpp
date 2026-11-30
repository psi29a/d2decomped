// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game mpq
// The 1.14d patch layer of an older install: LODPatch_114d.exe next to the
// MPQs ranks above the install's own (stale) patch_d2.mpq. The test links the
// real MPQs into a scratch folder with a made-up patch_d2.mpq beside the
// installer; the installer's COMPCODE.txt must answer, not the stale one.
// Skips (D2D_TEST_SKIPPED) without the three MPQs and the installer.
#include <StormLib.h>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <mpq.hpp>

#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <filesystem>
#include <string>

namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    const char* patch_installer = std::getenv("D2_PATCH_INSTALLER");
    const fs::path installer = patch_installer ? fs::path(patch_installer) : data_dir / "LODPatch_114d.exe";
    constexpr const char* mpqs[] = { "d2data.mpq", "d2exp.mpq", "d2char.mpq" };
    bool have_all = fs::exists(installer);
    for (const char* name : mpqs) have_all = have_all && fs::exists(data_dir / name);
    if (!have_all) {
        std::printf("SKIP: needs d2data.mpq, d2exp.mpq, d2char.mpq and LODPatch_114d.exe (D2_MPQ_DIR, D2_PATCH_INSTALLER)\n");
        return D2D_TEST_SKIPPED;
    }
    const auto scratch = fs::temp_directory_path() / ("d2d_test_patch_layer_" +
        std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    assert(fs::create_directory(scratch));
    try {
        for (const char* name : mpqs)
            fs::create_symlink(fs::absolute(data_dir / name), scratch / name);
        fs::create_symlink(fs::absolute(installer), scratch / "LODPatch_114d.exe");
    } catch (const fs::filesystem_error& error) {
        fs::remove_all(scratch);
        std::printf("SKIP: no symlinks here (%s)\n", error.what());
        return D2D_TEST_SKIPPED;
    }
    {
        HANDLE archive = nullptr;
        assert(SFileCreateArchive((scratch / "patch_d2.mpq").string<TCHAR>().c_str(), MPQ_CREATE_ARCHIVE_V1, 16, &archive));
        HANDLE file = nullptr;
        constexpr char stale[] = "stale patch_d2.mpq\n";
        assert(SFileCreateFile(archive, R"(data\global\excel\CompCode.txt)", 0, sizeof(stale) - 1, 0, 0, &file));
        assert(SFileWriteFile(file, stale, sizeof(stale) - 1, 0));
        assert(SFileFinishFile(file));
        assert(SFileCloseArchive(archive));
    }
    bool ok = false;
    {
        const auto data = d2d::game::open_game_data(scratch, {});
        if (!data) std::printf("FAIL: open_game_data failed\n");
        else {
            const auto compcode = data->mpqs.try_read(R"(data\global\excel\CompCode.txt)");
            ok = data->patched && compcode && compcode->size() >= 14 && std::memcmp(compcode->data(), "component\tcode", 14) == 0;
            if (!ok) std::printf("FAIL: the stale patch_d2.mpq answered before LODPatch_114d.exe\n");
        }
    }
    fs::remove_all(scratch);
    return ok ? 0 : 1;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
