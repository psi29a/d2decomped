// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// game.exe's -direct (switches.md "-direct and -txt"): a loose file under
// the game folder wins over every MPQ, the 1.14d patch included. A txt-only
// mod in game.exe's layout (data\global\excel\Gems.txt, Tal's letter changed)
// is read with --direct and not without. The game folder is a scratch one
// that links to the real MPQs. Needs the game data. Without it, the part that
// doesn't: with -direct a folder of loose files alone opens (FUN_004fab90
// returns 1 whatever its archives did, 0x4fac3f), without it there's no game.
// The gems.txt rewrite is from #867 (jarvis-jhk).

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
#include <system_error>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

constexpr const char* kGems = R"(data\global\excel\gems.txt)";

// gems.txt with Tal's (r07) letter replaced.
std::string with_tal_letter(const std::vector<std::byte>& gems, const std::string& letter) {
    std::istringstream table(std::string(reinterpret_cast<const char*>(gems.data()), gems.size()));
    std::string out;
    std::string line;
    std::size_t code_column = 0;
    std::size_t letter_column = 0;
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
            for (std::size_t column = 0; column < cells.size(); ++column) {
                if (cells[column] == "code") code_column = column;
                if (cells[column] == "letter") letter_column = column;
            }
            assert(letter_column != 0);
            header = false;
        } else if (cells.size() > letter_column && cells[code_column] == "r07") {
            cells[letter_column] = letter;
        }
        for (std::size_t column = 0; column < cells.size(); ++column) out += (column ? "\t" : "") + cells[column];
        out += "\r\n";
    }
    return out;
}

std::string tal(const fs::path& data_dir, const fs::path& patch, bool direct, bool txt) {
    auto data = open_game_data(data_dir, patch, false, direct, txt);
    assert(data);
    load_game_tables(*data, data->mpqs);
    // Another thread's handles (reopen) read the same layers.
    const auto first = data->mpqs.try_read(kGems);
    const auto again = data->mpqs.reopen().try_read(kGems);
    assert(first && again && *again == *first);
    return data->gem_letters["r07"];
}

}  // namespace

int main() try {
    {
        const fs::path loose = fs::temp_directory_path()
            / ("d2d_loose_" + std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
        fs::create_directories(loose / "data" / "global" / "excel");
        std::ofstream(loose / "data" / "global" / "excel" / "gems.txt", std::ios::binary) << "name\tcode\r\n";
        assert(!open_game_data(loose, {}, false, false));
        const auto alone = open_game_data(loose, {}, false, true);
        assert(alone && alone->mpqs.try_read(kGems));
        fs::remove_all(loose);
        std::printf("direct switch: loose files alone open\n");
    }
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: the game folder part: no d2data.mpq in %s\n", data_dir.string().c_str()); return 0; }
    const char* patch_env = std::getenv("D2_PATCH_INSTALLER");
    const fs::path patch = patch_env ? fs::path(patch_env) : fs::path{};

    // A game folder: the install's archives, linked, and a txt-only mod.
    const fs::path game = fs::temp_directory_path()
        / ("d2d_direct_" + std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    fs::create_directories(game);
    for (const auto& entry : fs::directory_iterator(data_dir)) {
        if (!entry.is_regular_file()) continue;
        std::error_code error;
        fs::create_symlink(fs::absolute(entry.path()), game / entry.path().filename(), error);
        if (error) {
            fs::remove_all(game);
            std::printf("SKIP: the game folder part: can't link %s here (%s)\n", entry.path().string().c_str(), error.message().c_str());
            return 0;
        }
    }
    const auto stock = open_game_data(game, patch);
    assert(stock);
    const auto gems = stock->mpqs.read(kGems);
    fs::create_directories(game / "Data" / "Global" / "Excel");
    std::ofstream(game / "Data" / "Global" / "Excel" / "Gems.TXT", std::ios::binary) << with_tal_letter(gems, "Bbb");

    assert(tal(game, patch, false, true) == "Tal");   // without -direct the MPQs' gems.txt
    // -direct alone: game.exe reads the MPQs' gems.bin over the loose .txt; d2d reads the .bin tables on 1.14d's data only.
    assert(tal(game, patch, true, false) == (stock->patched ? "Tal" : "Bbb"));
    assert(tal(game, patch, true, true) == "Bbb");    // -direct -txt: the loose file, over the patch too
    fs::remove_all(game);
    std::printf("direct switch: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_direct_switch: %s\n", error.what());
    return 1;
}
