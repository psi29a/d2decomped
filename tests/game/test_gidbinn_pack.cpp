// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What the Gidbinn altar's timer makes (FUN_005b9a30 -> FUN_005b9930 -> FUN_005a43e0 with the champion flag set): the guardian
// (class 407) goes through FUN_005a0760's roll like any boss the room fill makes, so with the table's chance it is a champion with
// one champion mod and no pack, else a unique with 1 + difficulty unique mods and FUN_005a0c00's 3 to 6 fetishes (rand(4) + 3).
//   test_gidbinn_pack EXPECT.txt [ROWS_PER_DIFFICULTY]
// reads the lines `game SEED DIFF KIND MODIDS PACK GLO GHI` that tools/emu/gidbinn_pack_expect.py makes from tools/emu/gidbinn_pack.py's
// output (game.exe run on its own real level; kind c champion, u unique; MODIDS the mod ids in order; GLO GHI the game's seed just before
// the call). For each row it runs d2d's real altar click and quest clock on a World whose game seed is set to GLO GHI, and compares the
// guardian's kind, exact mod ids in order and pack size with the row: the unit's seed is one step of that seed on both sides, so the
// comparison is seed by seed, not a set of outcomes. Without D2_MPQ_DIR and D2_PATCH_INSTALLER it prints SKIP (exit D2D_TEST_SKIPPED);
// with D2_REQUIRE_DATA=1 the same case fails.
#include <act3/blade.hpp>
#include <act3/guardian.hpp>
#include <case_input.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <install.hpp>
#include <level.hpp>
#include <uniques.hpp>
#include <object_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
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

struct Row {
    int seed = 0, diff = 0, pack = 0;
    char kind = '?';
    std::vector<int> mods;
    std::uint32_t game_low = 0, game_high = 0;
};

namespace {
int skip(const char* why) {
    const char* require = std::getenv("D2_REQUIRE_DATA");
    if (require && *require && *require != '0') { std::fprintf(stderr, "FAIL (D2_REQUIRE_DATA set): %s\n", why); return 1; }
    std::printf("SKIP: %s\n", why);
    return D2D_TEST_SKIPPED;
}
}

int main(int argc, char** argv) try {
    if (argc < 2) { std::fprintf(stderr, "usage: test_gidbinn_pack EXPECT.txt [SEEDS]\n"); return 1; }
    const int per_diff = argc > 2 ? d2d::test::arg_in(argv[2], 1, d2d::test::kMaxCases) : 150;
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!d2d::install::find_file(data_dir, "d2data.mpq")) return skip(("no d2data.mpq in " + data_dir.string()).c_str());
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    std::vector<Row> rows;
    {
        std::ifstream file(argv[1]);
        for (std::string line; std::getline(file, line);) {
            std::istringstream words(line);
            std::string tag, kind, mods;
            Row row;
            if (!(words >> tag) || tag != "game") continue;
            if (!(words >> row.seed >> row.diff >> kind >> mods >> row.pack >> row.game_low >> row.game_high) || row.diff < 0 || row.diff > 2 || (kind != "c" && kind != "u")) {
                std::fprintf(stderr, "test_gidbinn_pack: malformed expect line: %s\n", line.c_str());
                return 1;
            }
            row.kind = kind[0];
            for (std::size_t at = 0; mods != "-" && at < mods.size();) {
                row.mods.push_back(std::atoi(mods.c_str() + at));
                const auto comma = mods.find(',', at);
                at = comma == std::string::npos ? mods.size() : comma + 1;
            }
            rows.push_back(std::move(row));
        }
    }
    if (rows.empty()) { std::fprintf(stderr, "test_gidbinn_pack: no expect lines in %s\n", argv[1]); return 1; }
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) return skip("needs the 1.14d data (D2_PATCH_INSTALLER)");
    const Level* jungle = data->level(d2d::rules::BladeQuest::kFlayerJungle);
    if (!jungle) { std::fprintf(stderr, "no Flayer Jungle\n"); return 1; }
    auto hero = [&](Character& character, int diff) {
        d2d::rules::Rng rng(7);
        constexpr int kSorceress = 1;
        auto made = new_character(*data, kSorceress, "Pack", false, true, rng);
        character.character_class = kSorceress;
        character.name = "Pack";
        character.header = std::move(made.header);
        character.header.difficulty = {};
        character.header.difficulty[std::size_t(diff)] = 0x80 | 2;      // active difficulty, in act 3
        character.stats = made.stats;
        character.items = std::move(made.items);
        character.panel = panel_stats(*data, character.header, character.items, character.stats);
    };
    int altar = -1;
    float altar_x = 0, altar_y = 0;
    {                                                                    // the altar is made as its room comes up: walk the level once
        Character character;
        hero(character, 0);
        World prep(&*data, -1, -1);
        prep.enter(character);
        prep.arrive(jungle, jungle->start.first, jungle->start.second, "test");
        for (int y = 2; y < 192; y += 12)
            for (int x = 2; x < 64; x += 12) prep.fight.rooms_up(*jungle, float(x), float(y), true);
        for (std::size_t i = 0; i < jungle->npcs.size(); ++i)
            if (jungle->npcs[i].operate_fn == d2d::rules::operate_fn::kGidbinnAltar) altar = int(i);
        std::printf("Flayer Jungle objects after the walk: %zu, altar index %d\n", jungle->npcs.size(), altar);
        if (altar < 0) { std::fprintf(stderr, "no Gidbinn altar in the Flayer Jungle\n"); return 1; }
        altar_x = jungle->npcs[std::size_t(altar)].x;
        altar_y = jungle->npcs[std::size_t(altar)].y;
    }
    int mismatches = 0;
    std::array<int, 3> counted{};
    for (const Row& row : rows) {
        if (counted[std::size_t(row.diff)]++ >= per_diff) continue;
        Character character;
        hero(character, row.diff);
        World world(&*data, -1, -1);
        world.enter(character);
        world.fight.rng = d2d::rules::Rng(std::uint32_t(row.seed) * 2654435761u + 1);
        world.arrive(jungle, altar_x, altar_y + 1, "test");
        world.fight.rooms_up(*jungle, altar_x, altar_y, true);   // the altar's room comes up in this world (its objects are laid again on each arrival)
        altar = -1;
        for (std::size_t i = 0; i < jungle->npcs.size(); ++i)
            if (jungle->npcs[i].operate_fn == d2d::rules::operate_fn::kGidbinnAltar) altar = int(i);
        if (altar < 0) { std::fprintf(stderr, "seed %d: no altar after its room came up\n", row.seed); return 1; }
        world.actor->player.x = altar_x;                          // by the altar, in its room
        world.actor->player.y = altar_y;
        world.act3_join();
        std::uint32_t now_ms = 60 * kTickMs;
        world.operate(altar, now_ms);
        // the game's seed as game.exe had it just before the call; the timer draws the guardian's unit seed from it first
        for (int frame = 0; frame < 4000 && !world.blade.spawned; ++frame, now_ms += kTickMs) {
            world.fight.spawning.game.low = row.game_low;
            world.fight.spawning.game.high = row.game_high;
            world.tick({}, now_ms + kTickMs, now_ms);
        }
        if (!world.blade.spawned) { std::printf("diff %d seed %d: d2d made no guardian\n", row.diff, row.seed); ++mismatches; continue; }
        int lord = -1;                                        // the guardian by its unit id (Blade::guardian); the pack is what names it as its leader
        for (std::size_t i = 0; i < world.fight.monsters.size(); ++i)
            if (world.fight.monsters[i].id == world.blade.guardian) lord = int(i);
        if (lord < 0) { std::fprintf(stderr, "seed %d: the guardian is not in the monster list\n", row.seed); return 1; }
        const auto& guardian = world.fight.monsters[std::size_t(lord)];
        const char kind = guardian.boss == d2d::rules::Boss::champion ? 'c' : 'u';
        int pack = 0;
        for (const auto& monster : world.fight.monsters)
            if (monster.leader == lord && monster.boss == d2d::rules::Boss::minion) ++pack;
        if (kind != row.kind || guardian.mods != row.mods || pack != row.pack) {
            ++mismatches;
            const auto ids = [](const auto& list) {
                std::string text;
                for (const auto id : list) text += (text.empty() ? "" : ",") + std::to_string(int(id));
                return text.empty() ? std::string("-") : text;
            };
            std::printf("diff %d seed %d: d2d %c mods %s pack %d, game.exe %c mods %s pack %d\n", row.diff, row.seed, kind, ids(guardian.mods).c_str(), pack, row.kind, ids(row.mods).c_str(), row.pack);
        }
    }
    int compared = 0;
    for (const int seen : counted) compared += std::min(seen, per_diff);
    std::printf("rows %d, mismatches %d\n", compared, mismatches);
    return mismatches ? 1 : 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_gidbinn_pack: %s\n", error.what());
    return 1;
}
