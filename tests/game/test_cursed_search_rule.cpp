// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The driver's search dispatch for a monster on a special AI, with no game data (the made-up rows of test_data.hpp):
// FUN_005b1650 reads FUN_005b15d0(ctrl[0]), so the specials 10 and 11 (0x73d358 rows, search type 1) search by
// FUN_005de890 whatever the monster's own MonAI row says, and a miss stands without running its think. A SandMaggot (MonAI
// search type 4) on special 11, with no player in reach and not hit, stands 25 (nearest 35 or more) and draws no seed. The
// real-data twin is test_cursed_search_think; the oracle is tools/emu/cursed_search.py.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <test_data.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kRow = 5;
constexpr std::uint32_t kNow = 40000;

// One think of a made-up SandMaggot on `special`, the player 49 subtiles off (out of the search's 35).
Monster think_once(int special) {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    data.mon_bin.assign(kRow + 1, 0);
    for (int i = 0; i <= kRow; ++i) data.mon_bin[std::size_t(i)] = std::size_t(i);
    fixture.mon_level(1, 100, 10, 10, 10);
    auto& type = fixture.monster(kRow, "sandmaggot1");
    type.ai_name = "SandMaggot";
    type.can_walk = true;
    type.velocity = 4;
    type.diff[0].aidist = 40;

    Level here;
    here.id = d2d::rules::level_ids::kBloodMoor;
    here.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    here.walk.assign(80 * 80, 0);
    const Crowd crowd;
    std::vector<Missile> shots;
    d2d::rules::Rng rng(7);
    std::array<Foe, 1> foes{};
    foes[0].x = 15.9f;
    foes[0].y = 6.1f;
    foes[0].alive = true;
    d2d::rules::Rng spawn{ 0x5eed };
    std::vector<Monster> pack{ make_monster(data, kRow, 6.1f, 6.1f, spawn, 0) };
    auto& monster = pack[0];
    monster.special = special;
    monster.thought_ms = kNow - 40;
    monster.next_act = kNow;
    monster_update(data, here, monster, foes, rng, kNow, 0.04f, crowd, shots, pack);
    return pack[0];
}

}  // namespace

int main() try {
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::test::TestData fixture;
    fixture.data.mon_bin = { 0, 1, 2, 3, 4, 5 };
    fixture.mon_level(1, 100, 10, 10, 10);
    auto& type = fixture.monster(kRow, "sandmaggot1");
    type.ai_name = "SandMaggot";
    const auto unthought_seed = make_monster(fixture.data, kRow, 6.1f, 6.1f, spawn, 0).seed.low;

    for (const int special : { 10, 11 }) {
        const Monster stood = think_once(special);
        // Type 1's miss (FUN_005de890): no hit, no bit 0x40, the nearest 35 or more: stand 25, no think (no seed drawn).
        const bool stands = stood.special == special && stood.mode == "NU" && stood.next_act == kNow + 25 * 40;
        assert(stands);
        const bool undrawn = stood.seed.low == unthought_seed;
        assert(undrawn);
    }
    std::puts("OK: a monster on special 10 / 11 searches as type 1 whatever its own row says (FUN_005b1650, FUN_005b15d0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_cursed_search_rule: %s\n", error.what());
    return 1;
}
