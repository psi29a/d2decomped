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
#include <ai/units.hpp>
#include <case_input.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <rules.hpp>

#include <algorithm>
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
#include <utility>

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

// game.exe's chance for pinned monsters (monster_block.py game on these cases: FUN_00622720 natively on spawned units whose shield
// variant byte (monster data +0x0b) is set; V run). A row blocks only through NoShldBlock (Mephisto, Diablo, the Baal crab, the
// Doom Knight, Andariel with a ToBlock of 0 ...) or with a shield (MonStats2 SHv: buckler, large, kite and small shield codes; a
// skeleton's `nil` and a Fallen's torch do not count), by ToBlock of the difficulty; mBL, the block animation, plays no part.
struct Pin { const char* name; int difficulty, variant, chance; };
constexpr std::array<Pin, 32> kPins{ {
    { "skeleton1", 0, 0, 0 },       // `nil`: no shield
    { "skeleton1", 0, 1, 10 },      // buckler
    { "skeleton1", 0, 4, 10 },      // small shield
    { "skeleton1", 1, 1, 10 },
    { "skeleton1", 2, 3, 10 },
    { "skeleton5", 0, 2, 30 },
    { "skeleton6", 0, 1, 30 },
    { "skeleton8", 0, 0, 0 },       // by its own row (by_id lands one row early after a repeated Id)
    { "skeleton8", 0, 1, 30 },
    { "necroskeleton", 0, 0, 0 },
    { "necroskeleton", 0, 1, 3 },
    { "fallen1", 0, 0, 0 },
    { "fallen1", 0, 1, 9 },         // small shield
    { "fallen1", 0, 2, 9 },         // buckler
    { "fallen1", 0, 3, 0 },         // a torch is not a shield
    { "fallen3", 1, 2, 25 },
    { "fallen3", 1, 3, 0 },
    { "corruptrogue1", 0, 0, 0 },
    { "corruptrogue1", 0, 2, 12 },
    { "pantherwoman1", 0, 0, 15 },  // a one-entry list: a buckler
    { "slinger1", 2, 0, 15 },
    { "minion1", 0, 1, 0 },         // medium / heavy armour tiers are not shields
    { "zombie1", 0, 0, 0 },
    { "mephisto", 0, 0, 20 },       // NoShldBlock; mBL is 0
    { "mephisto", 1, 0, 40 },
    { "mephisto", 2, 0, 50 },
    { "diablo", 0, 0, 25 },
    { "diabloclone", 2, 0, 50 },
    { "baalcrab", 0, 0, 40 },
    { "doomknight1", 0, 0, 24 },
    { "andariel", 0, 0, 0 },        // NoShldBlock with a ToBlock of 0
    { "unraveler1", 1, 0, 15 },
} };

// The one place a missing data set turns into a skip, in every mode: a green run must not
// pass for a check that never ran (ctest lists exit D2D_TEST_SKIPPED as skipped).
int exit_without_data(const fs::path& data_dir, bool say = true) {
    if (fs::exists(data_dir / "d2data.mpq")) return 0;
    if (say) std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str());
    return D2D_TEST_SKIPPED;
}

}   // namespace

int main(int argc, char** argv) try {
    const std::string_view mode = argc > 1 ? std::string_view(argv[1]) : std::string_view{};
    const bool oracle = mode == "--monster-block" && argc > 2;
    if (!oracle && argc > 1) {
        std::printf("SKIP: an oracle mode, `test_monster_block --monster-block CASES`\n");
        return D2D_TEST_SKIPPED;
    }
    // Runs without any data: the no-data exit is the skip code, never 0.
    if (!oracle) {
        const int no_data_code = exit_without_data(fs::path("no/such/data/dir"), false);
        assert(no_data_code == D2D_TEST_SKIPPED);
    }
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (const int no_data = exit_without_data(data_dir)) return no_data;
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: 1.14d's tables: set D2_PATCH_INSTALLER\n"); return D2D_TEST_SKIPPED; }
    if (oracle) {
        std::ifstream cases(argv[2]);
        if (!cases) { std::fprintf(stderr, "FAIL: cannot open %s\n", argv[2]); return 1; }
        std::string line;
        while (std::getline(cases, line)) {
            if (line.empty() || line[0] == '#') continue;
            std::istringstream words(line);
            long id = 0;
            int difficulty = 0, variant = 0;
            std::string name;
            // The variant is one byte of the monster's data (monster_block.py writes it with bytes([variant])), the difficulty 0..2.
            if (!(words >> id >> name) || !d2d::test::read_in(words, difficulty, 0, 2) || !d2d::test::read_in(words, variant, 0, 255)) {
                std::fprintf(stderr, "FAIL: bad case line: %s\n", line.c_str());
                return 1;
            }
            std::printf("%ld %d\n", id, block_of(*data, name, difficulty, variant));
        }
        return 0;
    }
    for (const auto& pin : kPins) {
        const int got = block_of(*data, pin.name, pin.difficulty, pin.variant);
        assert(got == pin.chance);
    }
    // The cap of 75 (0x62280e), game.exe with Mephisto's stat 20 set to each value (monster_block.py cap; V run).
    const auto mephisto = data->monsters.by_id.find("mephisto");
    assert(mephisto != data->monsters.by_id.end());
    for (const auto& [value, chance] : std::array<std::pair<int, int>, 7>{ { { 0, 0 }, { 1, 1 }, { 74, 74 }, { 75, 75 }, { 76, 75 }, { 90, 75 }, { 200, 75 } } }) {
        data->monsters.types[mephisto->second].diff[0].to_block = value;
        const int got = block_of(*data, "mephisto", 0, 0);
        assert(got == chance);
    }
    std::printf("ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
