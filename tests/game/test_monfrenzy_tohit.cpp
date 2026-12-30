// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// MonFrenzy's strike (FUN_005cddd0) rolls to hit with the skill's to-hit (FUN_006449f0) added to the A2 rating.
// The bonuses are game.exe's (tools/emu/monfrenzy_strike.py); the data is made up.

#include <ai.hpp>
#include <ai/units.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <vector>

using namespace d2d::game;

namespace {

struct Case { int tohit, levtohit, level, bonus; };
constexpr Case kCases[] = {
#include "monfrenzy_tohit_cases.inc"
};

constexpr int kMonster = 1, kFrenzy = 215;
constexpr std::uint32_t kNow = 40'000;
constexpr int kRating = 100;                   // the made-up A2 rating
constexpr int kStrikes = 2000;

// Which of kStrikes strikes land, one a seed: a monster of rating `rating` in A2 with MonFrenzy at its action frame.
std::vector<bool> strikes(d2d::test::TestData& test, const Level& level, const Case& row, int rating) {
    auto& frenzy = test.skill(kFrenzy, "MonFrenzy");
    frenzy.srvdofunc = d2d::rules::ServerDoFunction::kMonFrenzy;
    frenzy.tohit = row.tohit;
    frenzy.levtohit = row.levtohit;
    test.data.monsters.types[kMonster].sk_lvl[0] = row.level;
    std::vector<bool> landed;
    const Crowd crowd;
    std::vector<Missile> missiles;
    for (int strike = 0; strike < kStrikes; ++strike) {
        Monster monster;
        monster.type = kMonster;
        monster.id = 1;
        monster.stats.level = 30;
        monster.stats.a2_min = monster.stats.a2_max = 10;
        monster.stats.to_hit2 = rating;
        monster.stats.hit_points = 100;
        monster.set_life_fine(100 << 8);
        monster.unit.x = 10.1f;
        monster.unit.y = 10.1f;
        monster.mode = "A2";
        monster.skill = kFrenzy;
        monster.mode_until = ~0u;
        monster.next_act = ~0u;                // no think: only the strike
        monster.scheduled_action_ms = kNow;
        monster.seed = d2d::rules::Rng{ std::uint32_t(strike) * 7919u + 1u };
        std::array<Foe, 1> foes{};
        foes[0].x = 10.5f;
        foes[0].y = 10.1f;
        foes[0].level = 30;
        foes[0].fighter.defense = 300;
        d2d::rules::Rng rng{ 3 };
        (void)monster_update(test.data, level, monster, foes, rng, kNow, 0.04f, crowd, missiles);
        assert(monster.struck);
        landed.push_back(foes[0].hits > 0);
    }
    return landed;
}

// How many of them landed.
std::size_t count(const std::vector<bool>& landed) {
    std::size_t hits = 0;
    for (const bool hit : landed) hits += hit ? 1u : 0u;
    return hits;
}

}  // namespace

// Each of game.exe's cases against a strike with no skill to-hit at the raised rating.
int main() try {
    d2d::test::TestData test;
    test.data.mon_bin.assign(0x200, std::size_t{ 0 });
    auto& type = test.monster(kMonster, "thornhulk1");
    type.skill[0] = "MonFrenzy";
    Level open;
    open.id = 2;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);

    for (const auto& row : kCases) {
        const auto with_skill = strikes(test, open, row, kRating);
        // The same strikes by a skill with no to-hit of its own, at the rating plus game.exe's bonus.
        const Case none{ 0, 0, row.level, 0 };
        const auto raised = strikes(test, open, none, kRating + row.bonus);
        assert(with_skill == raised);
        if (row.bonus < 30) continue;
        const auto plain = strikes(test, open, none, kRating);
        assert(count(with_skill) > count(plain));
    }
    std::printf("OK: MonFrenzy's strike adds the skill's to-hit to its A2 rating (%zu cases)\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::printf("test_monfrenzy_tohit: %s\n", error.what());
    return 1;
}
