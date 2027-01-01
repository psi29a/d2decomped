// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The frenzy state a landed blow puts on (FUN_005d8c70): one more charge, up to the skill's level, for
// auralencalc frames. A player's (Fight::frenzy) and a monster's MonFrenzy (monster_update) against game.exe's
// answers (tools/emu/frenzy_state.py); the data is made up.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <vector>

using namespace d2d::game;

namespace {

struct Case { int level, length, charges, after, frames, asked; };
constexpr Case kCases[] = {
#include "frenzy_state_cases.inc"
};

constexpr int kMonster = 1, kFrenzy = 147, kMonFrenzy = 215;
constexpr std::uint32_t kNow = 40'000;

d2d::rules::Calc constant(int value) {
    d2d::rules::Calc calc;
    calc.code = { { d2d::rules::Calc::Const, value } };
    return calc;
}

// The player's: the state found (or not), a blow, the state left.
void player(d2d::test::TestData& test, World& world, const Case& row) {
    auto& skill = test.skill(kFrenzy, "Frenzy");
    skill.srvdofunc = d2d::rules::ServerDoFunction::kFrenzy;
    skill.auralen = constant(row.length);
    world.fight.skill_level = [&row](int) { return row.level; };
    auto& states = world.actor->self_states;
    states.clear();
    if (row.charges >= 0) states.push_back({ kFrenzy, row.charges, kNow + 1, 1, {}, row.level });
    world.fight.frenzy(skill, kNow);
    assert(states.size() == 1);
    assert(states.front().level == row.after);             // the level its aurastats are read at
    assert(row.asked == row.after);
    assert(states.front().until == kNow + std::uint32_t(row.frames) * 40);
}

// A monster's: MonFrenzy's strike in A2, the same, on a hit; false on a miss, with nothing checked.
bool monster(d2d::test::TestData& test, const Level& level, const Case& row, std::uint32_t seed) {
    auto& frenzy = test.skill(kMonFrenzy, "MonFrenzy");
    frenzy.srvdofunc = d2d::rules::ServerDoFunction::kMonFrenzy;
    frenzy.auralen = constant(row.length);
    test.data.monsters.types[kMonster].sk_lvl[0] = row.level;
    const Crowd crowd;
    std::vector<Missile> missiles;
    Monster unit;
    unit.type = kMonster;
    unit.id = 1;
    unit.stats.level = 30;
    unit.stats.a2_min = unit.stats.a2_max = 10;
    unit.stats.to_hit2 = 100'000;
    unit.stats.hit_points = 100;
    unit.set_life_fine(100 << 8);
    unit.unit.x = 10.1f;
    unit.unit.y = 10.1f;
    unit.mode = "A2";
    unit.skill = kMonFrenzy;
    unit.mode_until = ~0u;
    unit.next_act = ~0u;                                    // no think: only the strike
    unit.scheduled_action_ms = kNow;
    unit.seed = d2d::rules::Rng{ seed };
    if (row.charges >= 0) unit.frenzy = { kMonFrenzy, row.charges, kNow + 1 };
    std::array<Foe, 1> foes{};
    foes[0].x = 10.5f;
    foes[0].y = 10.1f;
    foes[0].level = 1;
    d2d::rules::Rng rng{ 3 };
    (void)monster_update(test.data, level, unit, foes, rng, kNow, 0.04f, crowd, missiles);
    assert(unit.struck);
    if (foes[0].hits == 0) return false;
    assert(unit.frenzy.level == row.after);
    assert(unit.frenzy.until == kNow + std::uint32_t(row.frames) * 40);
    return true;
}

}  // namespace

int main() try {
    d2d::test::TestData test;
    test.data.mon_bin.assign(0x200, std::size_t{ 0 });
    auto& type = test.monster(kMonster, "thornhulk1");
    type.skill[0] = "MonFrenzy";
    Character character;
    character.character_class = d2d::d2s::kBarbarian;
    character.name = "Barbarian";
    World world(&test.data, -1, -1);
    world.enter(character);
    Level open;
    open.id = 2;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);

    int landed = 0;
    for (std::size_t i = 0; i < std::size(kCases); ++i) {
        player(test, world, kCases[i]);
        // The to-hit roll can miss: other seeds, until this case's strike lands.
        bool hit = false;
        for (std::uint32_t attempt = 0; attempt < 64 && !hit; ++attempt)
            hit = monster(test, open, kCases[i], std::uint32_t(i) * 7919u + 1u + attempt * 104'729u);
        assert(hit);
        ++landed;
    }
    std::printf("frenzy state: %zu cases, %d by a monster's strike\n", std::size(kCases), landed);
    assert(landed == int(std::size(kCases)));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
