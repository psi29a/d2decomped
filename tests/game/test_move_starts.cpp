// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The player's moving skills settle where they go before they cost anything. Whirlwind (FUN_005d8f50): a target in
// reach takes a plain attack, no path refuses it. Leap (FUN_005d9d50) and Leap Attack (FUN_005da540): no landing
// refuses them, a found one is held till they're down, so two leapers never share a subtile.

#include <ai/units.hpp>
#include <compcode.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <leap.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <optional>
#include <utility>

namespace {
using namespace d2d::game;
using d2d::rules::ServerDoFunction;
using d2d::rules::ServerStartFunction;
constexpr int kWhirl = 1, kLeapAttack = 2, kLeap = 3, kSide = 80;

struct Rig {
    GameData data;
    World world{ &data, 5, 5 };
    Level field;
    Rig() {
        data.skills.rows = {
            { .id = 0, .name = "Attack", .srvdofunc = ServerDoFunction::kAttack, .anim = "A1", .range = "h2h" },
            { .id = kWhirl, .name = "Whirlwind", .srvstfunc = ServerStartFunction::kWhirlwind, .srvdofunc = ServerDoFunction::kWhirlwind, .anim = "SQ", .mana = 5, .seqnum = 10 },
            { .id = kLeapAttack, .name = "Leap Attack", .srvstfunc = ServerStartFunction::kLeapAttack, .srvdofunc = ServerDoFunction::kLeapAttack, .anim = "SQ", .mana = 5, .seqnum = 14 },
            { .id = kLeap, .name = "Leap", .srvstfunc = ServerStartFunction::kLeap, .srvdofunc = ServerDoFunction::kLeap, .anim = "SC", .mana = 5 },
        };
        data.skills.rows[kLeap].aurarange = d2d::rules::compile_calc("20", data.skills.names);
        data.walk_velocity[0] = 6; data.run_velocity[0] = 9;
        for (const int mode : { kModeA1, kModeSC }) {
            std::array<std::uint8_t, 19> key{ 0, std::uint8_t(mode) };
            key[18] = std::uint8_t(d2d::compcode::wclass_id("hth"));
            data.composite_timings.emplace(key, GameData::AnimTiming{ .speed = 256, .frames = 4, .action = 2 });
        }
        field.id = d2d::rules::level_ids::kBloodMoor;
        field.ds1 = d2d::ds1::Map(16, 16, 1, 1);
        field.walk.assign(kSide * kSide, 0);
        world.level = &field;
        world.fight.enter(&field);
        world.fight.skill_level = [](int) { return 1; };
        world.actor->character.stats.values[d2d::d2s::kMana] = 20 * 256;
        world.actor->player.x = world.actor->player.y = 4.1f;             // subtile 20, 20
    }
    void wall(int x) { for (int y = 0; y < kSide; ++y) field.walk[std::size_t(y * kSide + x)] = 0x5; }
    std::int64_t mana() const { return world.actor->character.stats.fixed(d2d::d2s::kMana); }
    bool swing(int skill, float foe_x) {
        auto& foe = world.fight.monsters.emplace_back();
        foe.id = 42; foe.hit_points = 100;
        foe.unit.x = foe_x; foe.unit.y = 4.1f;
        auto& actor = *world.actor;
        actor.attack_mon = 0; actor.attack_skill = skill;
        actor.move_x = foe_x; actor.move_y = 4.1f;
        return world.fight.start_swing(1000);
    }
};
}  // namespace

int main() try {
    {
        Rig rig;
        const bool started_1 = rig.swing(kWhirl, 4.5f);
        assert(started_1);
        assert(rig.world.actor->swing_skill == 0 && rig.world.actor->pmode == kModeA1 && rig.mana() == 15);
    }
    {
        Rig rig;
        const bool started_2 = rig.swing(kWhirl, 7.1f);
        assert(started_2 && rig.world.actor->swing_skill == kWhirl && rig.world.actor->smove.active && rig.mana() == 15);
    }
    {
        Rig rig;                                                       // shut in
        for (int y = 19; y <= 21; ++y)
            for (int x = 19; x <= 21; ++x) if (x != 20 || y != 20) rig.field.walk[std::size_t(y * kSide + x)] = 0xc01;
        const bool started_3 = rig.swing(kWhirl, 7.1f);
        assert(!started_3 && rig.mana() == 20 && rig.world.actor->pmode < 0);
    }
    std::puts("OK: Whirlwind's start");

    {
        Rig rig;                                                       // the foe at 35, 20: down at 37, 20, two past it
        const bool started_4 = rig.swing(kLeapAttack, 7.1f);
        assert(started_4);
        auto& actor = *rig.world.actor;
        assert(actor.swing_skill == kLeapAttack && actor.landing_held && rig.mana() == 15);
        assert(actor.landing_mark.x.subtile() == 37 && actor.landing_mark.y.subtile() == 20);
        for (std::uint32_t now = 1000; actor.pmode >= 0 && now < 6000; now += kTickMs) rig.world.fight.player_modes(false, now, float(kTickMs) / 1000.f);
        assert(actor.player.x.subtile() == 37 && actor.player.y.subtile() == 20 && !actor.landing_held);
    }
    {
        Rig rig;
        rig.wall(28);
        const bool started_5 = rig.swing(kLeapAttack, 7.1f);
        assert(!started_5 && rig.mana() == 20 && !rig.world.actor->landing_held);
        rig.world.fight.monsters.clear();
        const bool started_6 = rig.swing(kLeapAttack, 4.5f);
        assert(started_6 && rig.world.actor->swing_skill == 0);   // in reach: a plain attack
    }
    const auto none = [](int, int) { return std::optional<std::pair<int, int>>{}; };
    const auto yes = [](int, int) { return true; };
    assert(!d2d::rules::leap_attack_landing(20, 20, 20, 20, yes, none, yes));        // on its own subtile
    assert(!d2d::rules::leap_attack_landing(20, 20, 30, 20, yes, none, yes));        // its spot taken, none free
    std::puts("OK: Leap Attack's start");

    {
        Rig rig;
        auto& first = *rig.world.actor;
        auto& second = rig.world.add_player();
        second.character.stats.values[d2d::d2s::kMana] = 20 * 256;
        second.player.x = 4.1f; second.player.y = 6.1f;
        rig.world.act_as(first);
        const bool started_7 = rig.world.fight.cast_missile(kLeap, 6.1f, 5.1f, 1000);
        assert(started_7 && first.landing_held);
        rig.world.act_as(second);
        const bool started_8 = rig.world.fight.cast_missile(kLeap, 6.1f, 5.1f, 1000);
        assert(started_8 && second.landing_held);
        assert(first.landing_mark.x.subtile() != second.landing_mark.x.subtile() || first.landing_mark.y.subtile() != second.landing_mark.y.subtile());
    }
    {
        Rig rig;
        rig.wall(24);
        const bool leapt = rig.world.fight.cast_missile(kLeap, 7.1f, 4.1f, 1000);
        assert(!leapt && rig.mana() == 20 && rig.world.actor->pmode < 0 && !rig.world.actor->landing_held);
    }
    std::puts("OK: Leap's start");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_move_starts: %s\n", error.what());
    return 1;
}
