// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A player's disguise body on the game's own tables (D2_MPQ_DIR; the 1.14d
// ones with D2_PATCH_INSTALLER): GameData::disguise_of, FUN_00645270 with
// FUN_00645190 as the draw asks them. Werewolf's state shows MonStats 430
// (40), Werebear's 431 (TG), in the mode the wolf's MonStats2 bits allow; a
// state with a player's look (gfxtype 2) or none shows the class's own.

#include <gamedata.hpp>
#include <gamedata_load.hpp>

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>
#include <string_view>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    // The list (data tables +0x17c): States.txt's disguise rows, in row order.
    assert(data->disguise_rows.size() == 7);
    const auto code = [&](const GameData::Disguise& shown) { return std::string_view(data->mon_npc[shown.row].code); };

    const std::string_view wolf[] = { "wolf" };
    const std::string_view bear[] = { "bear" };
    // PlrMode -> MonMode, then MonStats2's bits: the wolf has NU WL GH A1 A2 BL SC S1 S3 S4 KB RN.
    for (const auto& [mode, shown_mode] : { std::pair{ 7, "A1" }, std::pair{ 8, "A2" }, std::pair{ 3, "RN" }, std::pair{ 5, "NU" },
                                            std::pair{ 6, "WL" }, std::pair{ 11, "A1" }, std::pair{ 12, "S4" }, std::pair{ 14, "S1" },
                                            std::pair{ 0, "NU" }, std::pair{ 17, "NU" }, std::pair{ 18, "NU" }, std::pair{ 19, "KB" } }) {
        const auto shown = data->disguise_of(wolf, mode);
        if (!shown || code(*shown) != "40" || shown->mode != shown_mode)
            std::fprintf(stderr, "FAIL: wolf in player mode %d: %s %s, want 40 %s\n", mode, shown ? std::string(code(*shown)).c_str() : "-",
                         shown ? std::string(shown->mode).c_str() : "-", shown_mode);
        assert(shown && code(*shown) == "40" && shown->mode == shown_mode);
    }
    const auto shown_bear = data->disguise_of(bear, 9);
    assert(shown_bear && code(*shown_bear) == "TG" && shown_bear->mode == "BL");

    // No disguise, or a player's look (shadowwarrior, valkyrie: gfxtype 2): the class's own body.
    const std::string_view plain[] = { "poison", "cold" };
    const std::string_view shadow[] = { "shadowwarrior" };
    assert(!data->disguise_of(plain, 7));
    assert(!data->disguise_of(shadow, 7));
    // The first held state of the list decides: valkyrie (row 93) before wolf (139).
    const std::string_view both[] = { "wolf", "valkyrie" };
    assert(!data->disguise_of(both, 7));
    std::printf("OK: the wolf's and the bear's bodies as game.exe's look\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_disguise_body: %s\n", error.what());
    return 1;
}
