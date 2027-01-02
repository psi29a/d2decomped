// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Fire Hit's flag through the world tick (FUN_005cae40, FUN_005f0700): with the
// game's MPQs (D2_MPQ_DIR; 1.14d with D2_PATCH_INSTALLER), a Nightmare Sand
// Raider 7 (the three-event flurry) against a foe, its own think casting Fire
// Hit through ThinkCtx::use and monster_update striking, keeps
// Monster::fire_hit_landed as test_s1_strike's rule needs it: it rises only
// on a tick where a Fire Hit blow landed, a landed Fire Hit blow leaves it on,
// and it falls only when the next cast starts a swing.

#include <ai.hpp>
#include <ai/units.hpp>
#include <fs.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <skills.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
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
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    const auto raider = data->monsters.by_id.find("sandraider7");
    assert(raider != data->monsters.by_id.end());
    constexpr int kNightmare = 1;
    d2d::rules::Rng spawn{ 7 };
    std::vector<Monster> pack{ make_monster(*data, int(raider->second), 10.1f, 10.1f, spawn, kNightmare, true, 1, 2) };
    auto& monster = pack[0];
    monster.aware = true;
    Level arena;
    arena.id = 2;
    arena.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    arena.walk.assign(80 * 80, 0);
    std::array<Foe, 1> foes{};
    foes[0].x = 10.7f; foes[0].y = 10.1f; foes[0].level = 30;
    foes[0].fighter.defense = 1500;                              // some blows miss, so a swing has both histories
    const Crowd crowd;
    std::vector<Missile> missiles;
    d2d::rules::Rng rng{ 3 };
    std::uint32_t now = 40'000;
    monster.thought_ms = now - 40;
    monster.next_act = now;

    int rises = 0, falls = 0, landed_ticks = 0;
    bool was_landed = false;
    for (int frame = 0; frame < 15000; ++frame, now += 40) {
        foes[0].hits = 0; foes[0].damage = 0; foes[0].alive = true;
        const int skill = monster.skill;
        monster_update(*data, arena, monster, foes, rng, now, 0.04f, crowd, missiles, pack);
        missiles.clear();
        const auto* row = skill >= 0 ? data->skills.get(skill) : nullptr;
        const bool fire_hit = row && row->srvstfunc == d2d::rules::ServerStartFunction::kFireHit;
        const bool landed = monster.fire_hit_landed;
        if (landed && !was_landed) { ++rises; assert(fire_hit && foes[0].hits > 0); }
        if (!landed && was_landed) { ++falls; assert(monster.seq_done == 0 && !monster.struck); }
        if (fire_hit && foes[0].hits > 0) { ++landed_ticks; assert(landed); }
        was_landed = landed;
    }
    // Both histories happened: swings that landed (the flag rose, then the next cast cleared it) and the blows between.
    assert(rises > 5 && falls > 5 && landed_ticks >= rises);
    std::printf("OK: a Sand Raider's Fire Hit flag follows its landed blows (%d rises, %d falls, %d landed ticks)\n", rises, falls, landed_ticks);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_fire_hit_swing: %s\n", error.what());
    return 1;
}
