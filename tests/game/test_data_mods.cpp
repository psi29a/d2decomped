// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Data mods (d2d --mod)
// (gamedata_load.hpp set_mods, mpq.hpp Archive::directory). A mod is an .mpq
// or a folder with .mpq files and/or loose files under data/; mods rank above
// the 1.14d patch, the last in load order highest, a folder's loose files
// above its own .mpq. Checked on gems.txt's letter for the Tal rune (r07),
// which the tables read into GameData::gem_letters. Needs the game data.

#include <StormLib.h>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <mpq.hpp>

#include <cassert>
#include <chrono>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <fstream>
#include <ios>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr const char* kGems = R"(data\global\excel\gems.txt)";

// gems.txt with Tal's letter replaced (tab-separated, the header names "code" and "letter").
std::string with_tal_letter(const std::vector<std::byte>& gems, const std::string& letter) {
    std::istringstream table(std::string(reinterpret_cast<const char*>(gems.data()), gems.size()));
    std::string out, line;
    std::size_t code_column = 0, letter_column = 0;
    bool header = true;
    while (std::getline(table, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        std::vector<std::string> cells;
        for (std::size_t from = 0;;) {
            const auto tab = line.find('\t', from);
            cells.push_back(line.substr(from, tab == line.npos ? line.npos : tab - from));
            if (tab == line.npos) break;
            from = tab + 1;
        }
        if (header) {
            for (std::size_t i = 0; i < cells.size(); ++i) {
                if (cells[i] == "code") code_column = i;
                if (cells[i] == "letter") letter_column = i;
            }
            assert(letter_column != 0);
            header = false;
        } else if (cells.size() > letter_column && cells[code_column] == "r07") {
            cells[letter_column] = letter;
        }
        for (std::size_t i = 0; i < cells.size(); ++i) out += (i ? "\t" : "") + cells[i];
        out += "\r\n";
    }
    return out;
}

void write_mpq(const fs::path& path, const char* name, const std::string& contents) {
    HANDLE archive = nullptr;
    const bool created = SFileCreateArchive(path.string<TCHAR>().c_str(), MPQ_CREATE_ARCHIVE_V1, 16, &archive);
    assert(created);
    HANDLE file = nullptr;
    const bool opened = SFileCreateFile(archive, name, 0, DWORD(contents.size()), 0, MPQ_FILE_COMPRESS, &file);
    assert(opened);
    const bool written = SFileWriteFile(file, contents.data(), DWORD(contents.size()), MPQ_COMPRESSION_ZLIB);
    assert(written);
    const bool finished = SFileFinishFile(file);
    assert(finished);
    const bool closed = SFileCloseArchive(archive);
    assert(closed);
}

std::string tal_with(const fs::path& data_dir, const fs::path& patch, std::vector<fs::path> mods) {
    set_mods(std::move(mods));
    auto data = open_game_data(data_dir, patch);
    assert(data);
    load_game_tables(*data, data->mpqs);
    // Another thread's handles (reopen) see the same mods.
    const auto again = data->mpqs.reopen().try_read(kGems);
    assert(again && *again == *data->mpqs.try_read(kGems));
    return data->gem_letters["r07"];
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch_env = std::getenv("D2_PATCH_INSTALLER");
    const fs::path patch = patch_env ? fs::path(patch_env) : fs::path{};

    const std::string stock = tal_with(data_dir, patch, {});
    assert(stock == "Tal");
    const auto gems = [&] { auto data = open_game_data(data_dir, patch); assert(data); return data->mpqs.read(kGems); }();

    const auto scratch = fs::temp_directory_path() / ("d2d_data_mods_" +
        std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    // A: a folder (an unpacked mod) holding an .mpq.
    fs::create_directories(scratch / "a");
    write_mpq(scratch / "a" / "Mod.MPQ", kGems, with_tal_letter(gems, "Aaa"));
    // B: loose files, game.exe's -direct -txt layout, names in any case.
    fs::create_directories(scratch / "b" / "Data" / "Global" / "Excel");
    std::ofstream(scratch / "b" / "Data" / "Global" / "Excel" / "Gems.TXT", std::ios::binary) << with_tal_letter(gems, "Bbb");
    // C: a bare .mpq file, and a folder with both (its loose file wins).
    write_mpq(scratch / "c.mpq", kGems, with_tal_letter(gems, "Ccc"));
    fs::copy(scratch / "b", scratch / "both", fs::copy_options::recursive);
    write_mpq(scratch / "both" / "under.mpq", kGems, with_tal_letter(gems, "Ddd"));

    assert(tal_with(data_dir, patch, { scratch / "a" }) == "Aaa");
    assert(tal_with(data_dir, patch, { scratch / "b" }) == "Bbb");
    assert(tal_with(data_dir, patch, { scratch / "c.mpq" }) == "Ccc");
    assert(tal_with(data_dir, patch, { scratch / "a", scratch / "b" }) == "Bbb");   // the last wins
    assert(tal_with(data_dir, patch, { scratch / "b", scratch / "a" }) == "Aaa");
    assert(tal_with(data_dir, patch, { scratch / "both" }) == "Bbb");
    // Nothing usable in a mod: skipped, the game still loads.
    fs::create_directories(scratch / "empty");
    assert(tal_with(data_dir, patch, { scratch / "empty", scratch / "missing.mpq" }) == "Tal");
    assert(tal_with(data_dir, patch, {}) == "Tal");
    fs::remove_all(scratch);
    std::printf("data mods: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_data_mods: %s\n", error.what());
    return 1;
}
