// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What the Gidbinn altar's timer makes (FUN_005b9a30 -> FUN_005b9930 -> FUN_005a43e0 with the champion flag set): the guardian
// (class 407) goes through FUN_005a0760's roll like any boss the room fill makes, so with the table's chance it is a champion with
// one champion mod and no pack, else a unique with 1 + difficulty unique mods and FUN_005a0c00's 3 to 6 fetishes (rand(4) + 3).
//   test_gidbinn_pack EXPECT.txt [SEEDS]
// reads the lines `game SEED DIFF KIND MODS MINIONS` that tools/emu/gidbinn_pack.py prints (kind c champion, u unique) for game.exe
// run on its own real level, and for each difficulty runs the real altar click and quest clock of d2d's World SEEDS times (default
// 150), taking the guardian's kind, mod count and pack from the monsters it made. The two sides draw from different streams, so the
// comparison is of the SET of outcomes (kind, mods, minions) per difficulty, not seed by seed: a d2d outcome the game never showed, or a
// game outcome d2d never showed, is a mismatch. Without D2_MPQ_DIR and D2_PATCH_INSTALLER it prints SKIP (exit D2D_TEST_SKIPPED);
// with D2_REQUIRE_DATA=1 the same case fails.
#include <ai.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <install.hpp>
#include <level.hpp>
#include <object_ids.hpp>
#include <quests_act3.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <fstream>
#include <set>
#include <sstream>
#include <string>
#include <tuple>
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;
using Outcome = std::tuple<char, int, int>;   // kind (c / u), mods, minions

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
    const int seeds = argc > 2 ? std::atoi(argv[2]) : 150;
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!d2d::install::find_file(data_dir, "d2data.mpq")) return skip(("no d2data.mpq in " + data_dir.string()).c_str());
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    std::array<std::set<Outcome>, 3> game;
    {
        std::ifstream file(argv[1]);
        for (std::string line; std::getline(file, line);) {
            std::istringstream words(line);
            std::string tag, kind;
            int seed = 0, diff = 0, mods = 0, minions = 0;
            if (!(words >> tag) || tag != "game") continue;
            if (!(words >> seed >> diff >> kind >> mods >> minions) || diff < 0 || diff > 2 || (kind != "c" && kind != "u")) {
                std::fprintf(stderr, "test_gidbinn_pack: malformed expect line: %s\n", line.c_str());
                return 1;
            }
            game[std::size_t(diff)].insert({ kind[0], mods, minions });
        }
    }
    if (game[0].empty()) { std::fprintf(stderr, "test_gidbinn_pack: no expect lines in %s\n", argv[1]); return 1; }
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
        altar_x = jungle->npcs[std::size_t(altar)].x;
        altar_y = jungle->npcs[std::size_t(altar)].y;
        std::printf("Flayer Jungle objects after the walk: %zu, altar index %d\n", jungle->npcs.size(), altar);
        if (altar < 0) { std::fprintf(stderr, "no Gidbinn altar in the Flayer Jungle\n"); return 1; }
    }
    int mismatches = 0;
    for (int diff = 0; diff < 3; ++diff) {
        std::set<Outcome> seen;
        int missing = 0;
        for (int seed = 1; seed <= seeds; ++seed) {
            Character character;
            hero(character, diff);
            World world(&*data, -1, -1);
            world.enter(character);
            world.fight.rng = d2d::rules::Rng(std::uint32_t(seed) * 2654435761u + 1);
            world.fight.spawning.game = d2d::rules::Rng(std::uint32_t(seed) * 40503u + 17);
            world.arrive(jungle, altar_x, altar_y + 1, "test");
            world.fight.rooms_up(*jungle, altar_x, altar_y, true);   // the altar's room comes up in this world (its objects are laid again on each arrival)
            altar = -1;
            for (std::size_t i = 0; i < jungle->npcs.size(); ++i)
                if (jungle->npcs[i].operate_fn == d2d::rules::operate_fn::kGidbinnAltar) altar = int(i);
            if (altar < 0) { std::fprintf(stderr, "seed %d: no altar after its room came up\n", seed); return 1; }
            world.actor->player.x = altar_x;                          // by the altar, in its room
            world.actor->player.y = altar_y;
            world.act3_join();
            std::uint32_t now_ms = 60 * kTickMs;
            world.operate(altar, now_ms);
            for (int frame = 0; frame < 4000 && !world.blade.spawned; ++frame, now_ms += kTickMs) world.tick({}, now_ms + kTickMs, now_ms);
            if (!world.blade.spawned) { ++missing; continue; }
            char kind = '?';
            int mods = 0, minions = 0;
            int lord = -1;                                        // the guardian by its unit id (Blade::guardian); the pack is what names it as its leader
            for (std::size_t i = 0; i < world.fight.monsters.size(); ++i)
                if (world.fight.monsters[i].id == world.blade.guardian) lord = int(i);
            if (lord < 0) { std::fprintf(stderr, "seed %d: the guardian is not in the monster list\n", seed); return 1; }
            kind = world.fight.monsters[std::size_t(lord)].boss == d2d::rules::Boss::champion ? 'c' : 'u';
            mods = int(world.fight.monsters[std::size_t(lord)].mods.size());
            for (const auto& monster : world.fight.monsters)
                if (monster.leader == lord && monster.boss == d2d::rules::Boss::minion) ++minions;
            const Outcome outcome{ kind, mods, minions };
            seen.insert(outcome);
            if (!game[std::size_t(diff)].contains(outcome)) {
                ++mismatches;
                std::printf("diff %d seed %d: d2d %c mods %d minions %d is not an outcome of game.exe\n", diff, seed, kind, mods, minions);
            }
        }
        for (const auto& outcome : game[std::size_t(diff)])
            if (!seen.contains(outcome)) {
                ++mismatches;
                std::printf("diff %d: game.exe shows %c mods %d minions %d, d2d never in %d runs\n", diff, std::get<0>(outcome), std::get<1>(outcome), std::get<2>(outcome), seeds);
            }
        if (missing) { std::printf("diff %d: %d runs made no pack\n", diff, missing); mismatches += missing; }
        std::printf("diff %d: game outcomes %zu, d2d outcomes %zu\n", diff, game[std::size_t(diff)].size(), seen.size());
    }
    std::printf("mismatches %d\n", mismatches);
    return mismatches ? 1 : 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_gidbinn_pack: %s\n", error.what());
    return 1;
}
