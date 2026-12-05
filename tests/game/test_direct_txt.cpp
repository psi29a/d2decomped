// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game mpq
// game.exe's -direct and -txt (switches.md, "-direct and -txt";
// gamedata_load.hpp FileSwitches, mpq.hpp Archive::directory). First the
// folder reader on a scratch folder; then a txt-only mod, loose files under
// data\ beside the MPQs, loaded the way game.exe takes it: with -direct -txt
// its gems.txt is the table, with -direct alone or -txt alone it is not.
// Checked on gems.txt's letter for the Tal rune (r07), which the tables read
// into GameData::gem_letters. The second part needs the game data.

#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <mpq.hpp>

#include <cassert>
#include <cctype>
#include <chrono>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <fstream>
#include <ios>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

using namespace d2d::game;

namespace {

constexpr const char* kGems = R"(data\global\excel\gems.txt)";

fs::path scratch_folder(const char* what) {
    const auto path = fs::temp_directory_path() / (std::string("d2d_") + what + "_" +
        std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    fs::create_directories(path);
    return path;
}

void write(const fs::path& path, std::string_view text) {
    fs::create_directories(path.parent_path());
    std::ofstream(path, std::ios::binary) << text;
}

std::string text(const std::vector<std::byte>& bytes) { return { reinterpret_cast<const char*>(bytes.data()), bytes.size() }; }

// gems.txt with Tal's letter replaced (tab-separated, the header names "code" and "letter").
std::string with_tal_letter(const std::vector<std::byte>& gems, const std::string& letter) {
    std::istringstream table(text(gems));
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

// The folder reader alone: names match in any case, a part never leaves the
// folder, `serves` leaves a name to the archives below, and a file written
// after the folder was opened is seen (Storm looks on every open).
void folder_reader() {
    const auto root = scratch_folder("direct_folder");
    write(root / "Data" / "Global" / "Excel" / "Gems.TXT", "gems");
    write(root / "Data" / "local" / "ui" / "x.dc6", "dc6");
    write(root.parent_path() / (root.filename().string() + "_outside.txt"), "outside");
    const auto folder = d2d::mpq::Archive::directory(root);
    assert(folder.is_directory());
    assert(text(*folder.try_read(R"(data\global\excel\gems.txt)")) == "gems");
    assert(text(*folder.try_read("DATA/GLOBAL/EXCEL/GEMS.TXT")) == "gems");
    assert(folder.contains(R"(data\local\UI\X.dc6)"));
    assert(!folder.contains(R"(data\global\excel\armor.txt)"));
    assert(!folder.contains(R"(data\global\excel)"));   // a folder is no file
    assert(!folder.contains(""));
    assert(!folder.contains(R"(data\..\data\local\ui\x.dc6)"));
    assert(!folder.contains(R"(..\)" + root.filename().string() + "_outside.txt"));
    assert(!folder.open(R"(data\local\ui\x.dc6)"));     // no streaming from a folder
    write(root / "Data" / "Global" / "Excel" / "armor.txt", "armor");
    assert(text(*folder.try_read(R"(data\global\excel\armor.txt)")) == "armor");

    const auto no_txt = d2d::mpq::Archive::directory(root, [](std::string_view name) { return !name.ends_with(".txt"); });
    assert(!no_txt.contains(R"(data\global\excel\gems.txt)"));
    assert(no_txt.contains(R"(data\local\ui\x.dc6)"));

    bool threw = false;
    try { (void)d2d::mpq::Archive::directory(root / "missing"); } catch (const std::runtime_error&) { threw = true; }
    assert(threw);
    fs::remove(root.parent_path() / (root.filename().string() + "_outside.txt"));
    fs::remove_all(root);
}

std::string tal_with(const fs::path& data_dir, const fs::path& patch, FileSwitches switches) {
    set_file_switches(switches);
    auto data = open_game_data(data_dir, patch);
    assert(data);
    load_game_tables(*data, data->mpqs);
    // Another thread's handles (reopen) read the same files.
    const auto again = data->mpqs.reopen().try_read(kGems);
    assert(again && *again == *data->mpqs.try_read(kGems));
    // A loose file outside the tables is read with -direct alone too.
    const auto loose = data->mpqs.try_read(R"(data\local\direct_test.txt)");
    assert(loose.has_value() == switches.direct);
    return data->gem_letters["r07"];
}

}  // namespace

int main() try {
    folder_reader();
    std::printf("folder reader: ok\n");

    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch_env = std::getenv("D2_PATCH_INSTALLER");
    const fs::path patch = patch_env ? fs::path(patch_env) : fs::path{};

    // An install with a txt-only mod unpacked into it: the MPQs (and a
    // patch installer) linked into a scratch folder, the mod's files beside them.
    const auto install = scratch_folder("direct_txt");
    try {
        for (const auto& entry : fs::directory_iterator(data_dir)) {
            std::string extension = entry.path().extension().string();
            for (auto& letter : extension) letter = char(std::tolower(static_cast<unsigned char>(letter)));
            if (entry.is_regular_file() && (extension == ".mpq" || extension == ".exe"))
                fs::create_symlink(fs::absolute(entry.path()), install / entry.path().filename());
        }
    } catch (const fs::filesystem_error& error) {
        fs::remove_all(install);
        std::printf("SKIP: no symlinks here (%s)\n", error.what());
        return D2D_TEST_SKIPPED;
    }

    std::vector<std::byte> gems;
    {
        auto data = open_game_data(install, patch);
        assert(data);
        if (!data->patched) {
            fs::remove_all(install);
            std::printf("SKIP: no 1.14d patch data (D2_PATCH_INSTALLER)\n");
            return D2D_TEST_SKIPPED;
        }
        gems = data->mpqs.read(kGems);
    }
    assert(tal_with(install, patch, {}) == "Tal");
    write(install / "Data" / "Global" / "Excel" / "Gems.TXT", with_tal_letter(gems, "Mod"));
    write(install / "data" / "local" / "direct_test.txt", "loose");

    assert(tal_with(install, patch, { .direct = true, .txt = true }) == "Mod");
    // -direct alone: game.exe reads the tables from .bin, the mod's .txt is not one.
    assert(tal_with(install, patch, { .direct = true, .txt = false }) == "Tal");
    // -txt alone: game.exe compiles the archives' .txt and reads the archives' .bin.
    assert(tal_with(install, patch, { .direct = false, .txt = true }) == "Tal");
    assert(tal_with(install, patch, {}) == "Tal");
    set_file_switches({});
    fs::remove_all(install);
    std::printf("-direct -txt: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_direct_txt: %s\n", error.what());
    return 1;
}
