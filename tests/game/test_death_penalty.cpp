// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What a death costs a lone player killed by a monster: experience (FUN_005359f0), gold (FUN_005357d0),
// both through FUN_00535ab0 (called by FUN_00580ec0). Needs the MPQs (D2_MPQ_DIR, as test_game); it skips without.
// `--death-penalty CASES` prints, per case `id class diff level exp gold bank`, `id gold bank exp exp_lost
// gold_lost pile`: the cases of tools/emu/death_penalty.py, to diff against game.exe's.

#include <case_input.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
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

int main(int argc, char** argv) try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && data->town.id == 1 && !data->town.walk.empty());

    struct Outcome { std::int64_t gold, bank, exp, exp_lost, gold_lost, pile; };
    d2d::rules::Rng made_rng(7);
    // The class's character, set to the case's level, experience and gold, dies once on `difficulty`.
    const auto died = [&](int cls, int difficulty, std::int64_t level, std::int64_t exp, std::int64_t gold, std::int64_t bank, int killer = 0) {
        using namespace d2d::d2s;
        const auto made = new_character(*data, cls, "Headless", false, true, made_rng);
        Character saved;
        saved.character_class = cls;
        saved.name = "Headless";
        saved.header = made.header;
        saved.stats = made.stats;
        saved.items = made.items;
        for (auto& byte : saved.header.difficulty) byte = 0;
        saved.header.difficulty[std::size_t(difficulty)] = 0x80;
        saved.panel = panel_stats(*data, saved.header, saved.items, saved.stats);
        saved.stats.values[kLevel] = level; saved.stats.values[kExp] = exp;
        saved.stats.values[kGold] = gold; saved.stats.values[kGoldBank] = bank;
        World world(&*data, -1, -1);
        world.enter(saved);
        // enter() clamps what a save carries over its caps: set the case's values after it.
        auto& values = world.actor->character.stats.values;
        values[kLevel] = level; values[kExp] = exp; values[kGold] = gold; values[kGoldBank] = bank;
        world.loot.ground.clear();
        // The killer kinds of tools/emu/death_penalty.py: 0 none, 1 a monster without owner, 2 another player, 3 a monster
        // a player owns (a pet of the hero's list), 4 the dying player itself.
        const auto& actor_hero = *world.actor;
        if (killer == 1 || killer == 3 || killer == 5) world.actor->killer = { 1, 4242 };
        if (killer == 3 || killer == 5) world.actor->killer.player_owned = true;   // set by Fight::die when the life is lost
        if (killer == 3) { world.actor->pets.emplace_back(); world.actor->pets.back().monster.id = 4242; }   // 5: the owner already left the level
        if (killer == 2) world.actor->killer = { 0, actor_hero.id + 1000 };
        if (killer == 4) world.actor->killer = { 0, actor_hero.id };
        world.death_penalty(100000);
        std::int64_t pile = 0;
        for (const auto& ground : world.loot.ground) if (ground.item.code == "gld" || ground.gold > 0) pile += ground.gold;
        return Outcome{ values[kGold], values[kGoldBank], values[kExp], world.actor->exp_lost, world.actor->gold_lost, pile };
    };

    if (argc > 2 && std::string_view(argv[1]) == "--death-penalty") {
        std::ifstream cases(argv[2]);
        if (!cases) { std::fprintf(stderr, "death-penalty: cannot open %s\n", argv[2]); return 1; }
        const int killer = argc > 3 ? d2d::test::arg_in<int>(argv[3], 0, 4) : 0;
        std::string line;
        while (std::getline(cases, line)) {
            if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
            std::istringstream fields(line);
            std::string id;
            int cls = 0, difficulty = 0;
            std::int64_t level = 0, exp = 0, gold = 0, bank = 0;
            // Each field is checked against its range before it indexes anything (the class 0..6, the difficulty 0..2,
            // a level 1..99, the stats as the game's unsigned words).
            constexpr std::int64_t kWord = 0xffffffffLL;
            if (!(fields >> id) || !d2d::test::read_in(fields, cls, 0, 6) || !d2d::test::read_in(fields, difficulty, 0, 2) ||
                !d2d::test::read_in(fields, level, std::int64_t(1), std::int64_t(99)) || !d2d::test::read_in(fields, exp, std::int64_t(0), kWord) ||
                !d2d::test::read_in(fields, gold, std::int64_t(0), kWord) || !d2d::test::read_in(fields, bank, std::int64_t(0), kWord)) {
                std::fprintf(stderr, "death-penalty: bad case line: %s\n", line.c_str());
                return 1;
            }
            const auto got = died(cls, difficulty, level, exp, gold, bank, killer);
            std::printf("%s %lld %lld %lld %lld %lld %lld\n", id.c_str(), (long long)got.gold, (long long)got.bank, (long long)got.exp,
                        (long long)got.exp_lost, (long long)got.gold_lost, (long long)got.pile);
        }
        return 0;
    }

    // Level 20 Nightmare, 20,000 gold and 5,000 in the stash: 20 % of 25,000 is 5,000 (20,000 stay above
    // the floor of 10,000), taken from the purse; the other 15,000 fall.
    const auto start = data->exp_next[19];                 // the experience level 20 starts at
    const auto outcome = died(1, 1, 20, start + 100000, 20000, 5000);
    assert(outcome.gold == 0 && outcome.bank == 5000 && outcome.gold_lost == 5000 && outcome.pile == 15000);
    // Within the penalty of its level's start (FUN_005359f0 0x535a63..0x535a6f): the experience is the start + 1
    // and the corpse is told experience - start, one more than the points that went.
    const auto near_start = died(1, 1, 20, start + 10, 0, 0);
    assert(near_start.exp == start + 1 && near_start.exp_lost == 10);
    // The edge of the branch: one point over the penalty, the share still reaches the start + 1 and the corpse is told the share.
    const auto share = 5 * (data->exp_next[20] - start) / 100;       // Nightmare takes 5 percent of the level's span
    const auto edge = died(1, 1, 20, start + share + 1, 0, 0);
    assert(edge.exp == start + 1 && edge.exp_lost == share);
    // The killer decides whether the experience penalty runs at all (FUN_00535ab0 0x535ac4..0x535adb): a monster with no
    // owner and no killer take it, a player, a player's monster and the player itself do not (experience kept, nothing told).
    for (int killer = 0; killer <= 4; ++killer) {
        const auto kept = died(1, 1, 20, start + 100000, 0, 0, killer);
        const bool takes = killer <= 1;
        assert((kept.exp == start + 100000 - share) == takes && (kept.exp == start + 100000) == !takes);
        assert((kept.exp_lost == share) == takes && (kept.exp_lost == 0) == !takes);
    }
    // Gold keeps the penalty-time ownership lookup: a pet's kill whose owner has left the level (kind 5) is no player's kill
    // for the purse (purse emptied, 15000 dropped), while the experience share stays untaken (classified at die()).
    {
        const auto gone = died(1, 1, 20, start + 100000, 20000, 5000, 5);
        assert(gone.gold == 0 && gone.pile == 15000 && gone.gold_lost == 5000 && gone.exp == start + 100000 && gone.exp_lost == 0);
    }
    // Fight::die classifies a pet's kill while the pet's owner is in the level's hero list; a later lookup is not needed.
    {
        using namespace d2d::d2s;
        const auto made = new_character(*data, 1, "Headless", false, true, made_rng);
        Character saved;
        saved.character_class = 1; saved.name = "Headless"; saved.header = made.header; saved.stats = made.stats; saved.items = made.items;
        saved.panel = panel_stats(*data, saved.header, saved.items, saved.stats);
        World world(&*data, -1, -1);
        world.enter(saved);
        world.actor->pets.emplace_back(); world.actor->pets.back().monster.id = 4242;
        world.actor->struck_by = { 1, 4242 };
        world.fight.die(100000);
        assert(world.actor->killer.kind == 1 && world.actor->killer.player_owned);
        world.actor->pets.clear();
        world.actor->struck_by = { 1, 4243 };
        world.fight.die(100000);
        assert(!world.actor->killer.player_owned);
    }
    std::printf("OK: a death takes the purse's toll and the experience share\n");
    return 0;
} catch (const std::exception& e) {
    std::fprintf(stderr, "FAIL: %s\n", e.what());
    return 1;
}
