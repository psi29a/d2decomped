// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A curse's AI toggle (FUN_005b0e00 via game::ai_toggle, as Dim Vision's,
// Terror's, Cloak's and Howl's puts call it) on a monster on its own think
// whose MonAI row has an other think puts it on that other think, ctrl[0]
// the curse's special (0x5b0e7d..0x5b0e99): its next think runs the other
// think, and only that think's toggle starts the curse think. A fetish
// shaman stands a frame first, its Inferno state off (FUN_005f9950); a
// BatDemon in S4 waits there (FUN_005f4fd0). Needs the data; SKIPs without.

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
#include <limits>
#include <string>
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
    // The player right by the monster; the monster on its own think, Dim Vision's toggle (special 10), then its
    // thinks at kNow and one frame on.
    std::array<Foe, 1> foes{};
    foes[0].x = 6.5f; foes[0].y = 6.1f;
    const auto cursed = [&](const char* id, const char* mode, int state) {
        const auto row = data->monsters.by_id.find(id);
        assert(row != data->monsters.by_id.end());
        d2d::rules::Rng spawn{ 0x5eed };
        std::vector<Monster> pack{ make_monster(*data, int(row->second), 6.1f, 6.1f, spawn, 0) };
        auto& monster = pack[0];
        monster.aware = true;
        monster.ai_state = state;
        monster.breath_state = true;
        if (std::string(mode) != "NU") { monster.mode = mode; monster.mode_until = std::numeric_limits<std::uint32_t>::max(); }
        monster.thought_ms = kNow - 40;
        monster.next_act = kNow;
        ai_toggle(*data, monster, 10);
        assert(monster.special == 10 && monster.other);              // the swap: its other think, ctrl[0] 10
        monster_update(*data, here, monster, foes, rng, kNow, 0.04f, crowd, shots, pack);
        return pack;
    };
    auto shaman = cursed("fetishshaman1", "NU", 0);
    auto& first = shaman[0];
    // FUN_005f9950: state 0xc off, toggled to 10 in full, stands 1: no swing yet, its next think one frame on.
    assert(first.special == 10 && !first.other && !first.breath_state && first.mode != "A1" && first.next_act == kNow + 40);
    monster_update(*data, here, first, foes, rng, kNow + 40, 0.04f, crowd, shots, shaman);
    assert(first.special == 10 && first.thought_ms == kNow + 40);   // then Dim Vision's think (FUN_005e8020)
    auto bat = cursed("batdemon1", "S4", 2);
    // FUN_005f4fd0 in S4: +0x14 = 1, wait 1; still on its other think, S4 going on.
    assert(bat[0].special == 10 && bat[0].other && bat[0].mode == "S4" && bat[0].ai_state == 1);
    std::puts("OK: a curse puts an other-think monster on that think first (FUN_005b0e00 0x5b0e7d..0x5b0e99)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_other_think_curse: %s\n", error.what());
    return 1;
}
