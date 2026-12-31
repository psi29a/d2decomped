// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d pet/summon/vine hook verification (Issue #1271):
// replays all 14 frozen oracle rows from tools/emu/pets_hooks.py
// (tests/pets_hooks_cases.inc) through d2d's Fight methods:
//   - kVineCases (4 rows): Vine Attack (005d1cd0/005d1c30) via Fight::pet_cast
//   - kCyclerCases (2 rows): CorpseCycler (005d2a10) via Fight::pet_cast
//   - kGolemCases (2 rows): Fire Golem death FX (004ad0c0) via Fight::golem_blast
//   - kCeDo78Cases (4 rows): cltdofunc 78 (004f0cd0) via Fight::pet_cast
//   - kWolfCases (2 rows): DruidWolf dispatch (005ed710) via Fight::pets_turn
// The remaining 5 oracle-only functions (004f0c20, 005751a0, 005ded00,
// 00621ce0, 0063a2b0) plus the internal 0x5c-byte create struct assertions of
// 005d1c30 are covered directly by tools/emu/pets_hooks.py.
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

#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <exception>
#include <utility>

using namespace d2d::game;
using d2d::rules::Calc;
using d2d::rules::ServerDoFunction;
using d2d::rules::ServerStartFunction;

namespace {

#include "../pets_hooks_cases.inc"

constexpr std::uint32_t kNowMs = 1000;
constexpr int kSoundGolemExp = 42;

Calc make_const(int value) {
    Calc calc;
    calc.code = { { Calc::Const, value } };
    return calc;
}

int subtile_of(float coord) {
    return int(std::floor(coord * 5.f));
}

void add_missile(GameData& data, const char* name, int missile_id, int range = 20, int vel = 12) {
    GameData::MissileInfo info;
    info.name = name;
    info.id = missile_id;
    info.range = range;
    info.vel = vel;
    info.hitshift = 8;
    data.missiles.emplace(name, std::move(info));
}

Monster make_monster(int id, int type, float x, float y, bool alive) {
    Monster mon;
    mon.id = id;
    mon.type = type;
    mon.align = 0;
    mon.killable = true;
    mon.stats.level = 1;
    mon.stats.hit_points = 100;
    mon.hit_points = alive ? 100 : 0;
    mon.mode = alive ? "NU" : "DD";
    mon.unit.x = x;
    mon.unit.y = y;
    return mon;
}

void setup_level(Level& open) {
    open.id = 2;  // Blood Moor (not town)
    open.ds1 = d2d::ds1::Map(60, 60, 1, 1);
    open.walk.assign(std::size_t(60 * 5) * std::size_t(60 * 5), std::uint16_t(0));
    open.rooms.push_back({ .x = 0, .y = 0, .width = 60, .height = 60 });
}

void init_monster_types(GameData& data) {
    data.monsters.types.resize(3);
    data.mon_is_npc.assign(3, false);
    // Row 0: generic target / corpse (revive_takes flags for Fenris's corpse search).
    data.monsters.types[0].id = "zombie";
    data.monsters.types[0].size = 1;
    data.monsters.types[0].revive = true;
    data.monsters.types[0].corpse_sel = true;
    data.monsters.types[0].velocity = 4;
    data.monsters.types[0].can_walk = true;
    data.monsters.types[0].switch_ai = true;
    data.monsters.by_id["zombie"] = 0;
    // Row 1: firegolem.
    data.monsters.types[1].id = "firegolem";
    data.monsters.types[1].base = 1;
    data.monsters.types[1].size = 1;
    data.monsters.by_id["firegolem"] = 1;
    // Row 2: DruidWolf.
    data.monsters.types[2].id = "druidwolf";
    data.monsters.types[2].ai_name = "DruidWolf";
    data.monsters.types[2].size = 1;
    data.monsters.types[2].melee_rng = 2;
    data.monsters.types[2].skill[0] = "FenrisRage";
    data.monsters.types[2].sk_mode[0] = "A1";
    data.monsters.types[2].diff[0].aip = { 10, 0, 0, 20, 40 };
    data.monsters.types[2].diff[0].aidel = 10;
    data.monsters.by_id["druidwolf"] = 2;
    data.sound_index["necromancer_corpseexp_1"] = kSoundGolemExp;
}

}  // namespace

int main() try {
    d2d::test::TestData test;
    add_missile(test.data, "plaguevines", 55, 20, 12);
    add_missile(test.data, "cyclerdelay", 77, 20, 0);
    add_missile(test.data, "fireexplosion", 82, 20, 0);
    add_missile(test.data, "ce_a", 10, 20, 0);
    init_monster_types(test.data);

    Level open;
    setup_level(open);

    World world(&test.data, -1, -1);
    Character hero;
    hero.character_class = d2d::d2s::kDruid;
    hero.name = "Druid";
    world.enter(hero);
    world.level = &open;
    world.fight.enter(&open);
    auto& fight = world.fight;
    fight.skill_level = [](int) { return 4; };
    world.actor->player.x = 20.1f;
    world.actor->player.y = 20.1f;

    const Crowd empty_crowd;
    int replayed = 0;

    // 1. Replay Vine Attack (005d1cd0 / 005d1c30) through Fight::pet_cast.
    test.data.skills.rows.resize(16);
    auto& vine_summon = test.skill(10, "PoisonCreeper");
    vine_summon.srvdofunc = ServerDoFunction::kVine;
    vine_summon.sumskill[0] = "VineAttack";
    vine_summon.sumsk_calc[0] = make_const(4);

    auto& vine_atk = test.skill(11, "VineAttack");
    vine_atk.srvdofunc = ServerDoFunction::kVineAttack;
    vine_atk.srvmissilea = "plaguevines";

    static constexpr std::array<std::pair<int, int>, 4> kHeadings{
        { { 0, 1 }, { 0, -1 }, { 1, 0 }, { -1, 0 } }
    };
    for (const auto& row : kVineCases) {
        vine_atk.calc[0] = make_const(row.calc1);
        fight.monsters.clear();
        fight.monsters.push_back(make_monster(1, 0, 22.1f, 22.1f, true));
        Fight::Pet pet;
        pet.monster = make_monster(10, 0, 20.1f, 20.1f, true);
        pet.skill = vine_summon.id;
        pet.level = 4;
        pet.cast = vine_atk.id;
        pet.target = 0;
        pet.where = &open;

        fight.pending.clear();
        fight.pet_cast(pet, kNowMs, empty_crowd);
        assert(int(fight.pending.size()) == row.spawns);
        for (int idx = 0; idx < row.spawns; ++idx) {
            const auto& msl = fight.pending[std::size_t(idx)];
            assert(msl.bolt == idx);
            const auto [head_x, head_y] = kHeadings[std::size_t(idx & 3)];
            assert((head_x == 0 ? msl.velocity_x == 0.f : msl.velocity_x * float(head_x) > 0.f));
            assert((head_y == 0 ? msl.velocity_y == 0.f : msl.velocity_y * float(head_y) > 0.f));
        }
        ++replayed;
    }

    // 2. Replay CorpseCycler (005d2a10) through Fight::pet_cast.
    auto& cycler = test.skill(12, "CorpseCycler");
    cycler.srvstfunc = ServerStartFunction::kCorpseCycler;
    cycler.srvmissilea = "cyclerdelay";
    auto& delay = test.data.missiles["cyclerdelay"];
    delay.clt_do = 51; delay.clt_params[1] = 23; delay.clt_sub2_info = &delay;
    vine_summon.sumskill[1] = "CorpseCycler";
    vine_summon.sumsk_calc[1] = make_const(4);

    for (const auto& row : kCyclerCases) {
        fight.monsters.clear();
        auto corpse = make_monster(2, 0, 22.1f, 22.1f, false);
        corpse.corpse_used = row.already_used != 0;
        fight.monsters.push_back(std::move(corpse));

        Fight::Pet pet;
        pet.monster = make_monster(11, 0, 20.1f, 20.1f, true);
        pet.skill = vine_summon.id;
        pet.level = 4;
        pet.cast = cycler.id;
        pet.target = 0;
        pet.where = &open;

        fight.pending.clear();
        fight.pet_cast(pet, kNowMs, empty_crowd);
        assert(int(fight.pending.size()) == row.spawns);
        assert(fight.monsters[0].corpse_used);
        if (row.spawns > 0) assert(fight.monsters[0].corpse_hide_at == kNowMs + (23 + 1) * 40);   // as its explosion comes (client do 51, FUN_004d5dd0)
        ++replayed;
    }

    // 3. Replay Fire Golem death FX (004ad0c0) through Fight::golem_blast.
    static constexpr std::array<std::pair<int, int>, 5> kGolemOffsets{
        { { 0, 0 }, { 1, 1 }, { 1, -1 }, { -1, 1 }, { -1, -1 } }
    };
    for (const auto& row : kGolemCases) {
        fight.monsters.clear();
        fight.pending.clear();
        fight.cues.due.clear();

        Fight::Pet golem;
        golem.monster = make_monster(20, 1, 20.1f, 20.1f, false);
        golem.monster.mode = "DT";
        golem.monster.unit.mode_ms = kNowMs;
        golem.where = &open;

        const bool blew = fight.golem_blast(golem, kNowMs + std::uint32_t(row.frame) * 40);
        assert(blew == (row.spawns > 0));
        assert(int(fight.pending.size()) == row.spawns);
        const int golem_x = subtile_of(golem.monster.unit.x);
        const int golem_y = subtile_of(golem.monster.unit.y);
        for (int idx = 0; idx < row.spawns; ++idx) {
            const auto& blast = fight.pending[std::size_t(idx)];
            assert(blast.visual_only);
            assert(subtile_of(blast.x) == golem_x + kGolemOffsets[std::size_t(idx)].first);
            assert(subtile_of(blast.y) == golem_y + kGolemOffsets[std::size_t(idx)].second);
        }
        const int got_snd = fight.cues.due.empty() ? 0 : 1;
        assert(got_snd == row.played_sound);
        if (row.played_sound != 0) assert(fight.cues.due.front().sound == kSoundGolemExp);
        ++replayed;
    }

    // 4. Replay cltdofunc 78 (004f0cd0) prgsound gate through Fight::pet_cast (Death Sentry).
    // d2d skips client corpseexplosion visuals and queues prgsound when > 0.
    auto& ds_summon = test.skill(13, "Death Sentry");
    ds_summon.sumskill[0] = "SentryCE";
    auto& ds_ce = test.skill(14, "SentryCE");
    ds_ce.srvdofunc = ServerDoFunction::kCorpseExplosion;
    ds_ce.clt_do_func = 78;
    ds_ce.aurarange = make_const(5);
    ds_ce.calc[0] = make_const(60);
    ds_ce.calc[1] = make_const(100);
    ds_ce.calc[2] = make_const(50);

    for (const auto& row : kCeDo78Cases) {
        ds_ce.clt_missile_abc[0] = row.m1 >= 0 ? "ce_a" : "";
        ds_ce.prg_sound = row.prg_sound;
        fight.monsters.clear();
        fight.monsters.push_back(make_monster(3, 0, 22.1f, 22.1f, false));
        fight.cues.due.clear();

        Fight::Pet sentry;
        sentry.monster = make_monster(30, 0, 20.1f, 20.1f, true);
        sentry.skill = ds_summon.id;
        sentry.shot_level = 3;
        sentry.cast = ds_ce.id;
        sentry.target = 0;
        sentry.where = &open;

        fight.pet_cast(sentry, kNowMs, empty_crowd);
        const int got_snd = fight.cues.due.empty() ? 0 : 1;
        assert(got_snd == row.played_sound);
        if (row.played_sound != 0) {
            assert(fight.cues.due.front().sound == row.prg_sound);
        }
        if (std::strcmp(row.label, "happy_both") == 0) {
            // Already-used corpse must not queue a sound cue.
            fight.cues.due.clear();
            fight.pet_cast(sentry, kNowMs, empty_crowd);
            assert(fight.cues.due.empty());
        }
        assert(fight.monsters[0].corpse_used);
        ++replayed;
    }

    // 5. Replay DruidWolf dispatch (005ed710) through Fight::pets_turn.
    auto& rage = test.skill(15, "FenrisRage");
    rage.srvdofunc = ServerDoFunction::kFenrisRage;
    rage.auralen = make_const(500);

    for (const auto& row : kWolfCases) {
        // Place owner at (19.3, 20.1) so gap == 4 (1 < gap <= reach 6), avoiding follow(5).
        world.actor->player.x = 19.3f;
        world.actor->player.y = 20.1f;
        world.actor->player.goal_x = world.actor->target_x = 19.3f;
        world.actor->player.goal_y = world.actor->target_y = 20.1f;
        world.actor->warp_spot = { -1000, -1000 };
        fight.monsters.clear();
        fight.monsters.push_back(make_monster(4, 0, 20.3f, 20.1f, false));  // corpse 1 subtile off wolf, 5 off owner
        world.actor->pets.clear();
        Fight::Pet wolf;
        wolf.monster = make_monster(40, 2, 20.1f, 20.1f, true);
        wolf.monster.npc.hc_idx = row.hc_idx;
        wolf.monster.next_act = 0;
        wolf.where = &open;
        world.actor->pets.push_back(std::move(wolf));

        fight.pets_turn(kNowMs, 0.04f, empty_crowd, false);
        const bool raged = fight.monsters[0].corpse_used;
        assert(raged == (row.is_spirit == 0));
        ++replayed;
    }

    // Account honestly: all 14 dump rows replayed through d2d;
    // 5 oracle-only functions (004f0c20, 005751a0, 005ded00, 00621ce0,
    // 0063a2b0) plus 005d1c30's internal struct args are covered by pets_hooks.py.
    std::printf("OK: replayed %d oracle rows (5 oracle-only functions plus 005d1c30 struct args covered by pets_hooks.py)\n", replayed);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_pets_hooks: %s\n", error.what());
    return 1;
}
