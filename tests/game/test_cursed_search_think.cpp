// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A monster on a special AI searches by that special's row (FUN_005b1650 reads FUN_005b15d0(ctrl[0]); 0x73d358 rows
// 10 / 11 search type 1, row 12 type 0), not by its MonAI row. With the player out of reach: a frogdemon1 (MonAI type
// 5) under Dim Vision stands 25 (FUN_005de890) and its think doesn't run; a sandmaggot1 (type 4) just hit, under
// Terror, wanders 5; a sandmaggot1 Taunt left on its other think runs that think with no search, onto special 12's.
// Needs the data; SKIPs without.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <fs.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    Level here;
    here.id = d2d::rules::level_ids::kBloodMoor;
    here.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    here.walk.assign(80 * 80, 0);
    const Crowd crowd;
    std::vector<Missile> shots;
    d2d::rules::Rng rng(7);
    constexpr std::uint32_t kNow = 40000;
    // The player 49 subtiles off (out of the search's 35); the monster on `special`, `other` its other think, its
    // path target `chase`, its last mode `left`; one think at kNow.
    const auto think = [&](const char* id, int special, bool other, int chase, const char* left) -> Monster {
        const auto row = data->monsters.by_id.find(id);
        assert(row != data->monsters.by_id.end());
        std::array<Foe, 1> foes{};
        foes[0].x = 15.9f; foes[0].y = 6.1f;
        foes[0].id = -2;                                         // a player's (Fight::player_foe_id)
        d2d::rules::Rng spawn{ 0x5eed };
        std::vector<Monster> pack{ make_monster(*data, int(row->second), 6.1f, 6.1f, spawn, 0) };
        auto& monster = pack[0];
        monster.special = special;
        monster.other = other;
        monster.chase = chase;
        monster.left_mode = left;
        monster.thought_ms = kNow - 40;
        monster.next_act = kNow;
        monster_update(*data, here, monster, foes, rng, kNow, 0.04f, crowd, shots, pack);
        return std::move(monster);
    };
    const auto seed_of = [&](const char* id) {
        const auto row = data->monsters.by_id.find(id);
        d2d::rules::Rng spawn{ 0x5eed };
        return make_monster(*data, int(row->second), 6.1f, 6.1f, spawn, 0).seed.low;
    };
    const Monster frog = think("frogdemon1", 10, false, -1, "NU");
    const Monster maggot = think("sandmaggot1", 11, false, -1, "GH");
    const Monster taunted = think("sandmaggot1", 12, true, -2, "NU");
    // Type 1's miss (FUN_005de890): no hit, no bit 0x40, nearest 35 or more: stand 25, no think (no seed drawn).
    assert(frog.special == 10 && frog.mode == "NU" && frog.next_act == kNow + 25 * 40 && frog.seed.low == seed_of("frogdemon1"));
    // Just hit, with a WL: wander 5 (FUN_005de200).
    assert(maggot.special == 11 && maggot.wandering);
    // Row 12, type 0: no search, its other think (FUN_005f1750) toggles it to 12 in full, path target kept.
    assert(taunted.special == 12 && !taunted.other && taunted.chase == -2);
    std::puts("OK: a monster on a special AI searches by the special's row (FUN_005b1650, FUN_005b15d0(ctrl[0]))");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_cursed_search_think: %s\n", error.what());
    return 1;
}
