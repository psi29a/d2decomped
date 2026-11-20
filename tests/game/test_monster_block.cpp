// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The block chance a monster has against the player's blow (Monster::target(...).block): the real make_monster and the real
// target(), after the monster's shield component is set as spawn_monsters sets it.
//   `--monster-block CASES` reads tools/emu/monster_block.py's case lines (`id name difficulty variant`) and prints `id chance`;
//   `monster_block.py compare` checks it against game.exe (FUN_00622720 natively on a spawned unit, the unit's shield variant
//   byte, monster data +0xb, set to `variant`). Needs the MPQs and 1.14d's tables (D2_MPQ_DIR, D2_PATCH_INSTALLER); it skips
//   without.
//   no argument: game.exe's chance for pinned monsters (see kPins).

#include <ai.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <rules.hpp>

#include <array>
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>
#include <string_view>

using namespace d2d::game;
namespace fs = std::filesystem;

namespace {

// A monster of row `name` on `difficulty` whose shield layer (MonStats2 SHv, layer 7) holds its list's entry `variant`, as
// spawn_monsters puts the look's pick on the monster; its block chance against the player's blow. -1: no such row or variant.
int block_of(GameData& data, const std::string& name, int difficulty, int variant) {
    // By the row's own Id, not by_id: that map's index lands one row early for the Ids after a repeated one (docs/research/re/bugs.md).
    int type = -1;
    for (std::size_t row = 0; row < data.monsters.types.size() && type < 0; ++row)
        if (data.monsters.types[row].id == name) type = int(row);
    if (type < 0) return -1;
    const auto& info = data.monsters.types[std::size_t(type)];
    if (variant < 0 || variant >= std::max<int>(1, int(info.choices[7]))) return -1;
    d2d::rules::Rng spawn{ 0x5eed };
    Monster monster = make_monster(data, type, 10.f, 10.f, spawn, difficulty, false);
    if (std::size_t(variant) < info.parts[7].size()) monster.npc.comp[7] = info.parts[7][std::size_t(variant)];
    return monster.target(data).block;
}

}   // namespace

int main(int argc, char** argv) try {
    const std::string_view mode = argc > 1 ? std::string_view(argv[1]) : std::string_view{};
    const bool oracle = mode == "--monster-block" && argc > 2;
    if (!oracle && argc > 1) {
        std::printf("SKIP: an oracle mode, `test_monster_block --monster-block CASES`\n");
        return D2D_TEST_SKIPPED;
    }
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return oracle ? D2D_TEST_SKIPPED : 0; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: 1.14d's tables: set D2_PATCH_INSTALLER\n"); return oracle ? D2D_TEST_SKIPPED : 0; }
    if (oracle) {
        std::ifstream cases(argv[2]);
        if (!cases) { std::fprintf(stderr, "FAIL: cannot open %s\n", argv[2]); return 1; }
        std::string line;
        while (std::getline(cases, line)) {
            if (line.empty() || line[0] == '#') continue;
            std::istringstream words(line);
            long id = 0, difficulty = 0, variant = 0;
            std::string name;
            if (!(words >> id >> name >> difficulty >> variant) || difficulty < 0 || difficulty > 2) {
                std::fprintf(stderr, "FAIL: bad case line: %s\n", line.c_str());
                return 1;
            }
            std::printf("%ld %d\n", id, block_of(*data, name, int(difficulty), int(variant)));
        }
        return 0;
    }
    std::printf("ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
