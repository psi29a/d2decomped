// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A taunted monster thinks special AI 12's think (FUN_005e8340; the special
// table 0x73d358 row 12: search type 0, so no target search, FUN_005b1650)
// at the unit its path is at (Monster::chase, the caster after Taunt's do):
// its first think walks at it, in melee it strikes it (A1), whatever its own
// AI would pick, a ranged one too; with no owner it goes back on its own
// think, thinking next frame. Needs the data; SKIPs without it.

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
    constexpr int kPlayer = -2;                                  // the player's Foe::id
    // The player (foe 0) at `player_x`, the merc (foe 1) right by the monster at (6.1, 6.1); taunted: special 12,
    // the player its path target, AI word +0x14 `state`.
    const auto think = [&](const char* id, float player_x, int chase, int state) -> Monster {
        const auto row = data->monsters.by_id.find(id);
        assert(row != data->monsters.by_id.end());
        std::array<Foe, 2> foes{};
        foes[0].x = player_x; foes[0].y = 6.1f;
        foes[1].x = 6.5f; foes[1].y = 6.1f;
        foes[0].id = kPlayer; foes[1].id = -3;                   // Fight::player_foe_id, merc_foe_id
        d2d::rules::Rng spawn{ 0x5eed };
        std::vector<Monster> pack{ make_monster(*data, int(row->second), 6.1f, 6.1f, spawn, 0) };
        auto& monster = pack[0];
        monster.aware = true;
        monster.special = 12;
        monster.chase = chase;
        monster.ai_state = state;
        monster.thought_ms = kNow - 40;
        monster.next_act = kNow;
        monster_update(*data, here, monster, foes, rng, kNow, 0.04f, crowd, shots, pack);
        return std::move(monster);
    };
    const Monster first = think("zombie1", 9.1f, kPlayer, 0);
    assert(first.mode == "WL" && first.chase == kPlayer && first.ai_state == 1);   // walks at the player, not at the merc by it
    const Monster melee = think("zombie1", 6.5f, kPlayer, 1);
    assert(melee.mode == "A1" && melee.chase == kPlayer);                          // strikes the player
    const Monster shaman = think("fallenshaman1", 6.5f, kPlayer, 1);
    assert(shaman.mode == "A1" && shaman.chase == kPlayer);                        // a caster swings too
    const Monster alone = think("zombie1", 9.1f, -1, 1);
    assert(alone.special == 0 && alone.next_act == kNow + 40);               // no owner: its own think, next frame
    std::puts("OK: a taunted monster walks at and strikes its path target (special AI 12, FUN_005e8340)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_taunt_think: %s\n", error.what());
    return 1;
}
