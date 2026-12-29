// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d strike/corpse skill verification (Issue #1271):
// replays frozen oracle outputs from tools/emu/strike_hooks.py
// (tests/strike_hooks_cases.inc) through Fight::strike_bolts for Charged
// Strike (004f48f0) and Lightning Strike (004f4d90). The remaining 14 dump
// rows (Psychic Hammer, Dragon Talon, Find Item bucket tiers, Power Strike)
// and hook-only helpers (0057dca0, 0057e240, 005d81c0, 005d8470) are covered
// directly by tools/emu/strike_hooks.py.
// Zero-MPQ test using d2d::test::TestData.

#include <ai/units.hpp>
#include <character.hpp>
#include <d2s.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;
using d2d::rules::Calc;
using d2d::rules::ServerDoFunction;

namespace {

#include "../strike_hooks_cases.inc"

constexpr std::uint32_t kNowMs = 1000;

Calc make_const(int value) {
    Calc calc;
    calc.code = { { Calc::Const, value } };
    return calc;
}

int subtile_of(float coord) {
    return int(std::floor(coord * 5.f));
}

void add_missile(GameData& data, const char* name, int missile_id, int range = 20) {
    GameData::MissileInfo info;
    info.name = name;
    info.id = missile_id;
    info.range = range;
    info.vel = 12;
    info.hitshift = 8;
    data.missiles.emplace(name, std::move(info));
}

}  // namespace

int main() try {
    d2d::test::TestData test;
    add_missile(test.data, "bolt", 10, 20);

    test.data.monsters.types.resize(1);
    test.data.mon_is_npc.assign(1, false);

    Level open;
    open.id = 2;  // Blood Moor (0xa783 rejects town id 1)
    open.ds1 = d2d::ds1::Map(60, 60, 1, 1);
    open.walk.assign(std::size_t(60 * 5) * std::size_t(60 * 5), std::uint16_t(0));
    open.rooms.push_back({ .x = 0, .y = 0, .width = 60, .height = 60 });

    World world(&test.data, -1, -1);
    Character hero;
    hero.character_class = d2d::d2s::kAmazon;
    hero.name = "Amazon";
    world.enter(hero);
    world.level = &open;
    world.fight.enter(&open);
    auto& fight = world.fight;
    fight.skill_level = [](int) { return 5; };

    int replayed = 0;

    // 1. Replay Charged Strike (004f48f0) through Fight::strike_bolts.
    for (const auto& row : kChargedStrikeCases) {
        auto& skill = test.skill(1, "ChargedStrike");
        skill.srvdofunc = ServerDoFunction::kChargedStrike;
        skill.srvmissilea = "bolt";
        skill.calc[0] = make_const(row.count);

        world.actor->player.x = 20.1f;  // subtile 100
        world.actor->player.y = 40.1f;  // subtile 200
        fight.monsters.clear();
        Monster target;
        target.id = 1;
        target.hit_points = 100;
        target.unit.x = (float(row.start_x) + 0.5f) / 5.f;
        target.unit.y = (float(row.start_y) + 0.5f) / 5.f;
        fight.monsters.push_back(std::move(target));

        fight.pending.clear();
        fight.strike_bolts(skill, 0, kNowMs);
        assert(int(fight.pending.size()) == row.count);
        for (int idx = 0; idx < row.count; ++idx) {
            const auto& bolt = fight.pending[std::size_t(idx)];
            assert(bolt.bolt == idx);
            assert(subtile_of(bolt.x) == row.start_x && subtile_of(bolt.y) == row.start_y);
            assert(bolt.aim_at.has_value());
            assert(subtile_of(bolt.aim_at->first) == row.aim_x);
            assert(subtile_of(bolt.aim_at->second) == row.aim_y);
        }
        ++replayed;
    }

    // 2. Replay Lightning Strike (004f4d90) through Fight::strike_bolts (chain to next monster id).
    for (const auto& row : kLightningStrikeCases) {
        auto& skill = test.skill(2, "LightningStrike");
        skill.srvdofunc = ServerDoFunction::kLightningStrike;
        skill.srvmissilea = "bolt";
        skill.calc[0] = make_const(20);
        skill.calc[1] = make_const(row.data28);

        world.actor->player.x = 20.1f;
        world.actor->player.y = 40.1f;
        fight.monsters.clear();
        Monster struck;
        struck.id = 1;
        struck.type = 0;
        struck.hit_points = 100;
        struck.align = 0;
        struck.killable = true;
        struck.unit.x = (105.f + 0.5f) / 5.f;
        struck.unit.y = (203.f + 0.5f) / 5.f;
        Monster chain;
        chain.id = 2;
        chain.type = 0;
        chain.hit_points = 100;
        chain.align = 0;
        chain.killable = true;
        chain.unit.x = (float(row.aim_x) + 0.5f) / 5.f;
        chain.unit.y = (float(row.aim_y) + 0.5f) / 5.f;
        fight.monsters.push_back(std::move(struck));
        fight.monsters.push_back(std::move(chain));

        fight.pending.clear();
        fight.strike_bolts(skill, 0, kNowMs);
        assert(fight.pending.size() == 1);
        const auto& bolt = fight.pending.front();
        assert(bolt.hops == row.data28);
        // chain (112, 208) is (+7, +5) subtiles from struck (105, 203).
        assert(bolt.velocity_x > 0.f && bolt.velocity_y > 0.f);
        assert(std::abs(bolt.velocity_x * 5.f - bolt.velocity_y * 7.f) < 1e-4f);
        ++replayed;
    }

    // Account honestly: 2 replayed rows (Charged Strike, Lightning Strike);
    // 14 client/hook-only dump rows (6 Psychic Hammer, 2 Dragon Talon, 4 Find Item
    // buckets, 2 Power Strike) are covered directly by tools/emu/strike_hooks.py.
    std::printf("OK: replayed %d oracle rows (14 client/hook-only dump rows covered by strike_hooks.py)\n", replayed);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_strike_hooks: %s\n", error.what());
    return 1;
}
