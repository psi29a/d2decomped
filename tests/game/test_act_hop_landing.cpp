// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Where the caravan and the boat put the hero: FUN_00579d60 asks FUN_0054b830 for a level and a spawn index (Warriv in the
// camp: Lut Gholein index 0; Warriv in Lut Gholein: the camp, index 5; Meshif in Kurast Docks: Lut Gholein, index 5), and
// FUN_0061b060 turns the index into the tile of the DS1's spawn special (30 + n: index n, 31 + n: index 5 + n) and the free
// subtile nearest it. Lut Gholein has index 0 at its south gate and index 5 at the harbour, so the boat's landing is the harbour.
//   test_act_hop_landing EXPECT.txt
// reads the lines `expect CLASS SEED X Y` that tools/emu/act_hop_landing.py prints (kept in tools/emu/act_hop_landing.expect) for game.exe (level-relative subtiles) and
// runs the real World::deal(cmd::Caravan) on the real level for each; any other line is ignored. Without D2_MPQ_DIR (a directory with
// d2data.mpq) and D2_PATCH_INSTALLER (the 1.14d patch installer) it prints SKIP and exits D2D_TEST_SKIPPED (ctest: skipped, not passed); with
// D2_REQUIRE_DATA=1 the same case fails (exit 1), so a re-check can not pass by skipping.

#include <act1/andariel.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <install.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <protocol.hpp>
#include <quest.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;
namespace ids = d2d::rules::monster_ids;
namespace level_ids = d2d::rules::level_ids;

namespace {
struct Expect { int cls; std::uint32_t seed; int x, y; };

int skip(const char* why) {
    const char* require = std::getenv("D2_REQUIRE_DATA");
    if (require && *require && *require != '0') { std::fprintf(stderr, "FAIL (D2_REQUIRE_DATA set): %s\n", why); return 1; }
    std::printf("SKIP: %s\n", why);
    return D2D_TEST_SKIPPED;
}
}

int main(int argc, char** argv) try {
    if (argc < 2) { std::fprintf(stderr, "usage: test_act_hop_landing EXPECT.txt\n"); return 1; }
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!d2d::install::find_file(data_dir, "d2data.mpq")) return skip(("no d2data.mpq in " + data_dir.string()).c_str());
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    std::vector<Expect> wanted;
    {
        std::ifstream expect_file(argv[1]);
        for (std::string line; std::getline(expect_file, line);) {
            std::istringstream words(line);
            std::string tag;
            Expect one{};
            long long seed = 0;
            if (!(words >> tag) || tag != "expect") continue;
            if (!(words >> one.cls >> seed >> one.x >> one.y) || seed < 0 || seed > 0xffffffffLL) {
                std::fprintf(stderr, "test_act_hop_landing: malformed or out-of-range expect line: %s\n", line.c_str());
                return 1;
            }
            one.seed = std::uint32_t(seed);
            wanted.push_back(one);
        }
    }
    if (wanted.empty()) { std::fprintf(stderr, "test_act_hop_landing: no expect lines in %s\n", argv[1]); return 1; }
    int mismatches = 0;
    for (const auto& want : wanted) {
        auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, want.seed);
        if (!data || !data->patched) return skip("the data part needs 1.14d's (D2_PATCH_INSTALLER)");
        d2d::rules::Rng rng(7);
        constexpr int kSorceress = 1;
        auto made = new_character(*data, kSorceress, "Hop", false, true, rng);
        Character character;
        character.character_class = kSorceress;
        character.name = "Hop";
        character.header = std::move(made.header);
        character.stats = made.stats;
        character.items = std::move(made.items);
        character.panel = panel_stats(*data, character.header, character.items, character.stats);
        World world(&*data, -1, -1);
        world.enter(character);
        // Where the NPC stands and what it needs: the packet's own gates (quest 6 bit 0 for Warriv in the camp) are set the
        // way the bits are set in play, the rest of the hop is the real command.
        const int home_level = want.cls == ids::kMeshifAct3 ? level_ids::kKurastDocks : want.cls == ids::kWarrivAct2 ? level_ids::kLutGholein : 1;
        const Level* from = home_level == 1 ? &data->town : data->level(home_level);
        if (!from) { std::fprintf(stderr, "no level %d\n", home_level); return 1; }
        d2d::rules::quest::set(world.quests(), d2d::rules::AndyQuest::kQuest, 0);
        world.arrive(from, from->start.first, from->start.second, "test");
        int npc = -1;
        for (std::size_t i = 0; i < from->npcs.size(); ++i)
            if (from->npcs[i].hc_idx == want.cls) { npc = int(i); break; }
        if (npc < 0) { std::fprintf(stderr, "level %d has no NPC %d\n", home_level, want.cls); return 1; }
        const Level* before = world.level;
        world.deal(cmd::Caravan{ npc }, 0);
        const int got_x = int(std::floor(world.actor->player.x * 5)), got_y = int(std::floor(world.actor->player.y * 5));
        const bool moved = world.level != before;
        const bool same = moved && got_x == want.x && got_y == want.y;
        std::printf("class %d seed %u: game.exe %d,%d  d2d %s %d,%d  %s\n", want.cls, want.seed, want.x, want.y, moved ? "arrived" : "STAYED", got_x, got_y, same ? "equal" : "DIFFERS");
        mismatches += !same;
    }
    std::printf("mismatches %d of %zu\n", mismatches, wanted.size());
    return mismatches ? 1 : 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_act_hop_landing: %s\n", error.what());
    return 1;
}
