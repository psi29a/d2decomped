// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Telekinesis's start (srvstfunc 12, FUN_005c9030) at a monster: at most aurarange subtiles off, the squared
// distance between the subtiles. The cases are game.exe's (tools/emu/telekinesis_start.py), the data made up.

#include <character.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

namespace {

struct Case { int type, dx, dy, range, hostile, town, caster_town, taken; };
constexpr Case kCases[] = {
#include "telekinesis_start_cases.inc"
};

constexpr int kZombie = 1, kTelekinesisId = 43;

}  // namespace

// Each monster case out of town: the start and what a refusal leaves.
int main() try {
    d2d::test::TestData test;
    auto& skill = test.skill(kTelekinesisId, "Telekinesis");
    skill.srvstfunc = d2d::rules::ServerStartFunction::kUnitInReach;   // Skills.txt srvstfunc 12, FUN_005c9030
    skill.srvdofunc = d2d::rules::ServerDoFunction::kTelekinesis;
    skill.anim = "SC";
    skill.in_town = true;
    test.monster(kZombie, "zombie1");
    Level open;
    open.ds1 = d2d::ds1::Map(32, 32, 1, 1);                // 160 x 160 subtiles, nothing blocked
    open.walk.assign(160 * 160, 0);
    Character character;
    character.character_class = d2d::d2s::kSorceress;
    character.name = "Sorceress";
    character.stats.values[d2d::d2s::kLevel] = 30;
    character.stats.values[d2d::d2s::kMana] = 100 << 8;

    int checked = 0;
    for (const auto& row : kCases) {
        if (row.type != 1 || !row.hostile || row.town || row.caster_town) continue;   // d2d's monsters, out of town
        World world(&test.data, -1, -1);
        world.enter(character);
        world.level = &open;
        auto& fight = world.fight;
        fight.enter(&open);
        fight.skill_level = [](int) { return 1; };
        fight.skill_base = fight.skill_level;
        auto& actor = *world.actor;
        constexpr int kAt = 80;                             // the caster's subtile
        actor.player.x = (kAt + 0.5f) / 5;
        actor.player.y = (kAt + 0.5f) / 5;
        test.data.skills.rows[kTelekinesisId].aurarange.code = { { d2d::rules::Calc::Const, row.range } };
        auto& foe = fight.monsters.emplace_back();
        foe.type = kZombie;
        foe.id = 901;
        foe.stats.hit_points = foe.hit_points = 100;
        foe.mode = "NU";
        foe.unit.x = (float(kAt + row.dx) + 0.5f) / 5;
        foe.unit.y = (float(kAt + row.dy) + 0.5f) / 5;
        actor.attack_mon = 0;
        const bool started = fight.cast_missile(kTelekinesisId, foe.unit.x, foe.unit.y, 400'000);
        assert(started == (row.taken != 0));
        assert((actor.pmode >= 0) == started);             // refused: no cast mode
        assert((actor.attack_mon == 0) == started);        // and the click is spent
        ++checked;
    }
    assert(checked >= 8);
    std::printf("OK: Telekinesis starts at a monster within aurarange subtiles, not past it (%d cases)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_telekinesis_range: %s\n", error.what());
    return 1;
}
