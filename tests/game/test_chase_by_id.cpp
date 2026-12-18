// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A monster's chase (Monster::chase) names its foe by Foe::id, not by its place in the frame's foe list: the Fight
// rebuilds that list every frame (the players, their mercs, then each side's pets), so a pet erased before the one
// chased (a Raise Skeleton past its cap, a pet's death) moves the one chased a place up, and one made (a new pet,
// the monster block) takes its old place. Here a curse cast (do 30) lands round the unit its caster chases, pet B,
// after pet A before it is gone and pet C made after it. A frame whose list lacks B has no target for the chase,
// and the chase is kept. No game data (test_data.hpp).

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

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

// The pets' ids are their places in the first frame's list (the player and its merc, then A, B), so that list reads
// the same by place or by id; the later lists do not.
constexpr int kPetA = 2, kPetB = 3, kPetC = 4;

Foe at(float x, float y, int id, bool pet) {
    Foe foe;
    foe.x = x; foe.y = y; foe.id = id; foe.pet = pet;
    return foe;
}

}   // namespace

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
    curse.aurarange.code = { { d2d::rules::Calc::Const, 3 } };   // 3 subtiles: each unit below is 10 or more from the others
    Level here;
    here.id = d2d::rules::level_ids::kBloodMoor;
    here.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    here.walk.assign(80 * 80, 0);
    const Foe player = at(2.f, 2.f, -2, false), merc = at(2.f, 12.f, -3, false);
    const Foe pet_a = at(6.f, 6.f, kPetA, true), pet_b = at(10.f, 6.f, kPetB, true), pet_c = at(10.f, 10.f, kPetC, true);
    // The caster's curse cast at B, the list before its action frame `before` and on it and after `after`: whom it put
    // the curse on, by id, and the chase it ends with.
    struct Cast { std::vector<int> cursed; int chase = -1; };
    const auto cast = [&](const std::vector<Foe>& before, const std::vector<Foe>& after) {
        d2d::rules::Rng spawn{ 0x5eed };
        std::vector<Monster> pack{ make_monster(data, 0, 6.f, 9.f, spawn, 0) };
        auto& caster = pack[0];
        // Its SC: 10 frames, the action at 5 (the COF's timing, set as the cache would hold it).
        std::string key = caster.npc.root + "/" + caster.npc.code + "/SC/" + std::string(cof_weapon_class(caster.npc, "SC"));
        for (const auto& component : caster.npc.comp) key += "/" + component;
        data.npc_timings[key] = GameData::AnimTiming{ .speed = 256, .frames = 10, .action = 5 };
        caster.aware = true;
        caster.chase = kPetB;
        caster.skill = kCurse;
        constexpr std::uint32_t kStart = 40000;
        set_mode(data, caster, "SC", kStart);
        caster.next_act = caster.mode_until + 40;                // no think till the cast's done
        const Crowd crowd;
        std::vector<Missile> missiles;
        d2d::rules::Rng rng(7);
        std::vector<Foe> foes = before;
        monster_update(data, here, caster, foes, rng, kStart, 0.04f, crowd, missiles, pack);
        Cast out;
        for (std::uint32_t now = kStart + 40; now < caster.mode_until && out.cursed.empty(); now += 40) {
            foes = after;                                        // the frame's list, built anew
            monster_update(data, here, caster, foes, rng, now, 0.04f, crowd, missiles, pack);
            for (const auto& foe : foes)
                if (foe.cursed.skill == kCurse) out.cursed.push_back(foe.id);
        }
        out.chase = caster.chase;
        return out;
    };
    const std::vector<Foe> first{ player, merc, pet_a, pet_b };
    const auto kept = cast(first, first);
    assert(kept.cursed == std::vector<int>{ kPetB } && kept.chase == kPetB);
    std::puts("OK: a curse cast at pet B lands round B");
    const auto moved = cast(first, { player, merc, pet_b, pet_c });   // A erased, C made: B one place up, C in its old place
    std::printf("A gone, C made: cursed %zu (first id %d), chase %d\n", moved.cursed.size(), moved.cursed.empty() ? -1 : moved.cursed.front(),
                moved.chase);
    assert(moved.cursed == std::vector<int>{ kPetB } && moved.chase == kPetB);
    std::puts("OK: with pet A gone and pet C made, the chase still names B, not the unit now in B's old place");
    // B missing from the list on its action frame: no target that frame (the nearest of the player's side instead),
    // and the chase stays on B.
    const auto missing = cast(first, { player, merc, pet_c });
    assert(missing.chase == kPetB);
    assert(missing.cursed == std::vector<int>{ kPetC });              // C is the nearest of the player's side
    std::puts("OK: a frame whose list lacks B has no chase target, and keeps the chase");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_chase_by_id: %s\n", error.what());
    return 1;
}
