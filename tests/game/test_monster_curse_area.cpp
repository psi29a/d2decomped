// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A monster's curse cast (do 30, FUN_005c37c0; an Oblivion Knight's MonCurseCast, FUN_005ce2b0 at 0x5ce4c1, the same)
// takes each foe within the curse's aurarangecalc of the target's spot by FUN_0056e780: each unit's subtile against the
// spot's, dx^2 + dy^2 <= r^2 (rules::area_reach; tools/emu/area_walk.py runs it with game.exe). The target at x 8.01
// (subtile 40, low in it), a made-up radius of 10 subtiles: a foe at 10.19 (subtile 50, 10 off; 10.9 subtiles by the
// exact distance) is in; one at 10.21 (subtile 51) is out. No game data (test_data.hpp).

#include <ai.hpp>
#include <ai/units.hpp>
#include <cof_anim.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <vector>

using namespace d2d::game;

int main() try {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    auto& witch = fixture.monster(0, "witch");
    witch.velocity = 4;
    witch.size = 2;
    fixture.mon_level(1, 100, 10, 10, 10);
    constexpr int kCurse = 1;
    auto& curse = fixture.skill(kCurse, "Amplify Damage");
    curse.srvdofunc = d2d::rules::ServerDoFunction::kCurse;
    curse.aurarange.code = { { d2d::rules::Calc::Const, 10 } };
    Level here;
    here.id = d2d::rules::level_ids::kBloodMoor;
    here.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    here.walk.assign(80 * 80, 0);
    const auto cast_at = [&](float near_x) {
        d2d::rules::Rng spawn{ 0x5eed };
        std::vector<Monster> pack{ make_monster(data, 0, 6.1f, 8.01f, spawn, 0) };
        auto& caster = pack[0];
        // Its SC: 10 frames, the action at 5 (the COF's timing, set as the cache would hold it).
        std::string key = caster.npc.root + "/" + caster.npc.code + "/SC/" + std::string(cof_weapon_class(caster.npc, "SC"));
        for (const auto& component : caster.npc.comp) key += "/" + component;
        data.npc_timings[key] = GameData::AnimTiming{ .speed = 256, .frames = 10, .action = 5 };
        caster.aware = true;
        caster.chase = -2;                                       // the target's Foe::id (a player's)
        caster.skill = kCurse;
        constexpr std::uint32_t kStart = 40000;
        set_mode(data, caster, "SC", kStart);
        caster.next_act = caster.mode_until + 40;                // no think till the cast's done
        std::array<Foe, 2> foes{};
        foes[0].x = 8.01f; foes[0].y = 8.01f;                    // the target: subtile (40, 40), low in it
        foes[0].id = -2;
        foes[1].x = near_x; foes[1].y = 8.01f;
        const Crowd crowd;
        std::vector<Missile> missiles;
        d2d::rules::Rng rng(7);
        for (std::uint32_t now = kStart; now < caster.mode_until && foes[0].cursed.skill < 0; now += 40)
            monster_update(data, here, caster, foes, rng, now, 0.04f, crowd, missiles, pack);
        std::printf("target cursed %d, foe at %.2f (subtile %d) cursed %d\n", foes[0].cursed.skill, double(near_x), int(near_x * 5),
                    foes[1].cursed.skill);
        assert(foes[0].cursed.skill == kCurse);
        return foes[1].cursed.skill == kCurse;
    };
    assert(cast_at(10.19f));     // 10 subtiles off (10.9 by the exact distance): in
    assert(!cast_at(10.21f));    // 11 off: out
    std::puts("OK: a monster's curse cast takes the foes by their subtiles round the target's (FUN_0056e780)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_monster_curse_area: %s\n", error.what());
    return 1;
}
