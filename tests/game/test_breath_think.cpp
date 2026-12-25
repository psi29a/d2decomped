// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A think filed under a breath runs when it comes due. Taunt's do (FUN_005d8570) drops the taunted monster's
// think events (type 2) and files one next frame (0x5d8728, 0x5d8741), the breath's events 0 and 1 not touched;
// the think (special AI 12, FUN_005e8340) starts a mode (FUN_005a7c20), which drops events 0 and 1
// (FUN_00553990), so the breath ends. A think that sets no mode (special 12 with no owner) leaves it going.
// Needs the data; SKIPs without it.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <skills.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <limits>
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
    if (!data->patched) { std::printf("SKIP: 1.14d's MonStats: set D2_PATCH_INSTALLER\n"); return D2D_TEST_SKIPPED; }
    const auto breath_id = data->skills.by_name.find("mon inferno sentry");
    assert(breath_id != data->skills.by_name.end());
    const auto& breath = *data->skills.get(breath_id->second);
    assert(breath.srvdofunc == d2d::rules::ServerDoFunction::kMonsterBreath);
    Level here;
    here.id = d2d::rules::level_ids::kBloodMoor;
    here.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    here.walk.assign(80 * 80, 0);
    const Crowd crowd;
    std::vector<Missile> shots;
    d2d::rules::Rng rng(7);
    constexpr std::uint32_t kNow = 40000;
    constexpr int kPlayer = -2;                                  // the player's Foe::id
    // A Zombie breathing (its run not due for 10 frames, its end 20 on), Taunt's do just done: special 12, the
    // player its path target, its think filed next frame at kNow; the player `player_x` away, or none (`chase`).
    const auto taunted = [&](float player_x, int chase) -> Monster {
        const auto row = data->monsters.by_id.find("zombie1");
        assert(row != data->monsters.by_id.end());
        std::array<Foe, 1> foes{};
        foes[0].x = player_x; foes[0].y = 6.1f; foes[0].id = kPlayer;
        d2d::rules::Rng spawn{ 0x5eed };
        std::vector<Monster> pack{ make_monster(*data, int(row->second), 6.1f, 6.1f, spawn, 0) };
        auto& monster = pack[0];
        monster.aware = true;
        set_mode(*data, monster, "SC", kNow - 5 * 40);
        monster.mode_until = std::numeric_limits<std::uint32_t>::max();   // the breath holds its mode
        monster.breath = breath.id;
        monster.breath_state = true;
        monster.breath_next = kNow + 10 * 40;
        monster.breath_until = kNow + 20 * 40;
        monster.special = 12;
        monster.chase = chase;
        monster.thought_ms = kNow - 5 * 40;
        monster.next_act = kNow;
        monster_update(*data, here, monster, foes, rng, kNow, 0.04f, crowd, shots, pack);
        return std::move(monster);
    };
    const Monster walking = taunted(9.1f, kPlayer);
    assert(walking.mode == "WL" && walking.breath < 0);          // its think walked it at the caster: the breath ended
    const Monster alone = taunted(9.1f, -1);
    assert(alone.special == 0 && alone.mode == "SC" && alone.breath >= 0);   // no owner: no mode set, the breath goes on
    std::puts("OK: a think filed under a breath runs; its mode start ends the breath, one that sets none leaves it");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_breath_think: %s\n", error.what());
    return 1;
}
