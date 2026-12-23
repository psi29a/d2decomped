// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A save that can't be written whole keeps the old one (CharacterStore,
// save_file.hpp). The file size limit (RLIMIT_FSIZE: write(2) answers EFBIG,
// as a full disk answers ENOSPC) is set below the save's size: the save says
// why it failed, the live .d2s is byte-identical and no temp file is left.
// Before, the stream was checked before its close, so the short temp file was
// renamed over the live save and the save reported success.

#include <character_store.hpp>
#include <d2s.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <fstream>
#include <ios>
#include <iterator>
#include <span>
#include <string>
#include <vector>

#ifndef _WIN32
#include <csignal>
#include <sys/resource.h>
#include <unistd.h>
#endif

namespace fs = std::filesystem;
using namespace d2d::game;

#ifndef _WIN32
static std::vector<char> read_all(const fs::path& path) {
    std::ifstream stream(path, std::ios::binary);
    return { std::istreambuf_iterator<char>(stream), {} };
}
#endif

int main() try {
#ifdef _WIN32
    std::printf("SKIP: the file size limit is POSIX's\n");
    return D2D_TEST_SKIPPED;
#else
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && data->item_tables);
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    const auto dir = fs::temp_directory_path() / ("d2d_save_full_disk_" + std::to_string(::getpid()));
    fs::remove_all(dir);
    const CharacterStore store{ dir, &*data->item_tables };
    d2d::rules::Rng rng(7);
    const auto made = new_character(*data, 1, "Fulldisk", false, true, rng);
    assert(store.save(made.header, made.stats, made.items).empty());
    const auto file = store.path("Fulldisk");
    const auto before = read_all(file);
    assert(before.size() > 64);

    // A save from before 1.10 by that name stays as it is, whoever writes.
    auto old_save = before;
    old_save[4] = 92;
    const auto put = [&](const std::vector<char>& bytes) { std::ofstream(file, std::ios::binary).write(bytes.data(), std::streamsize(bytes.size())); };
    put(old_save);
    const auto refused = store.save(made.header, made.stats, made.items);
    const auto refused_bytes = store.save_bytes("Fulldisk", std::as_bytes(std::span(before)));
    assert(refused == d2d::d2s::kTooOldReason && refused_bytes == refused && read_all(file) == old_save);
    put(before);

    std::signal(SIGXFSZ, SIG_IGN);
    rlimit old{};
    getrlimit(RLIMIT_FSIZE, &old);
    rlimit low = old;
    low.rlim_cur = 32;
    if (setrlimit(RLIMIT_FSIZE, &low) != 0) { std::printf("SKIP: no file size limit here\n"); fs::remove_all(dir); return D2D_TEST_SKIPPED; }
    auto stats = made.stats;
    const auto why = store.save(made.header, stats, made.items);
    setrlimit(RLIMIT_FSIZE, &old);
    std::printf("save under the limit: \"%s\"\n", why.c_str());
    assert(!why.empty());                                  // the failure is reported
    assert(read_all(file) == before);                      // the live save as it was
    assert(!fs::exists(dir / "Fulldisk.d2s.tmp"));         // no temp file left
    std::printf("save_full_disk: ok\n");
    fs::remove_all(dir);
    return 0;
#endif
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
