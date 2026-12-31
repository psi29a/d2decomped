// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// When Frenzy's charge goes on (do 9, FUN_005d8e00): at the do after a landed blow (FUN_005d8c70 reads the
// flag the last FUN_005d8b10 left), hit or miss. Two-axe swings through the real Fight, each event's blow made
// to land or miss by the monster's defense (a swing that doesn't come out as the row says is retried with
// another seed), against game.exe's charges (tools/emu/frenzy_do.py). On made-up rows: runs without the MPQs.

#include <ai/units.hpp>
#include <character.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <player_relations.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <utility>

using namespace d2d::game;
using d2d::rules::ServerDoFunction;

namespace {

constexpr int kEvents = 6, kFrenzy = 147, kLife = 50000, kTries = 200;

struct Case { int level, hits, alone; std::array<int, kEvents> charges; };
constexpr Case kCases[] = {
#include "frenzy_do_cases.inc"
};

}  // namespace

// A swing of the row's sequence, the state's length far past the test.
int main() try {
    d2d::test::TestData test;
    test.monster(0, "fallen");
    test.skill(0, "Attack").srvdofunc = ServerDoFunction::kAttack;
    auto& row_of = test.skill(kFrenzy, "Frenzy");
    row_of.srvdofunc = ServerDoFunction::kFrenzy;
    row_of.anim = "SQ";
    row_of.seqnum = 11;                                          // two events, one a hand (sequences.hpp)
    row_of.weapsel = 3;
    row_of.auralen.code = { { d2d::rules::Calc::Const, 100000 } };
    Character character;
    character.character_class = d2d::d2s::kBarbarian;
    character.name = "Barbarian";
    World world(&test.data, -1, -1);
    world.enter(character);
    Level moor;
    moor.id = d2d::rules::level_ids::kBloodMoor;
    moor.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    moor.walk.assign(80 * 80, 0);
    world.level = &moor;
    auto& fight = world.fight;
    fight.enter(&moor);
    auto& actor = *world.actor;
    actor.player.x = actor.player.y = 4.1f;
    actor.character.stats.values[d2d::d2s::kLevel] = 20;          // to hit: the levels' share past the 5 % floor
    int level = 1;
    fight.skill_level = [&level](int) { return level; };
    fight.skill_base = fight.skill_level;
    const int frenzy = kFrenzy;

    const auto charges = [&] {
        const auto held = std::ranges::find(actor.self_states, frenzy, &Fight::SelfState::skill);
        return held == actor.self_states.end() ? -1 : held->level;
    };
    const auto place = [&](int life) {
        fight.monsters.clear();
        Monster made;
        made.type = 0; made.id = 90;
        made.stats.level = 1;
        made.stats.hit_points = made.hit_points = life;
        made.set_life_fine(life << 8);
        made.unit.x = actor.player.x + 0.4f; made.unit.y = actor.player.y;
        fight.add_monster(std::move(made));
    };
    std::uint32_t now = 1000;
    // Starts a swing at monster 0 and returns it ready to tick.
    const auto start = [&] {
        actor.character.stats.values[d2d::d2s::kLife] = actor.character.stats.values[d2d::d2s::kMana] = 100 << 8;
        actor.attack_skill = frenzy; actor.attack_mon = 0; actor.pmode = -1;
        now += 40;
        const bool started = fight.start_swing(now);
        assert(started && actor.swing_skill == frenzy && !actor.seq.empty());
    };
    // Ticks to the swing's next event: true if it came.
    const auto next_event = [&] {
        const int before = actor.seq_struck;
        for (int tick = 0; tick < 100 && actor.pmode >= 0; ++tick) {
            now += 40;
            fight.player_modes(true, now, 0.04f);
            if (actor.seq_struck > before) return true;
        }
        return false;
    };
    const auto finish = [&] {
        for (int tick = 0; tick < 100 && actor.pmode >= 0; ++tick) { now += 40; fight.player_modes(true, now, 0.04f); }
        assert(actor.pmode < 0);
    };
    // Life left alone by a miss, taken by a hit.
    const auto defend = [&](bool hit) {
        fight.monsters[0].stats.armor_class = hit ? 0 : 1'000'000;
        actor.player_combat.ar_base = actor.player_combat.attack_rating = 10'000;
        actor.player_combat.phys_lo = actor.player_combat.phys_hi = 10 << 8;
    };

    // One try of a row: false when a blow didn't come out as the row's bit says (to-hit is 5..95 %).
    const auto attempt = [&](const Case& row, std::uint32_t seed) {
        level = row.level;
        fight.new_game(0);
        actor.self_states.clear();
        actor.hit_records = {};
        actor.seed = d2d::rules::Rng{ seed };
        place(kLife);
        for (int event = 0; event < kEvents; ++event) {
            if (event % 2 == 0) {
                if (event > 0) finish();
                start();
            }
            const bool alone = event % 2 != 0 && (row.alone >> event & 1) != 0;
            const bool hit = (row.hits >> event & 1) != 0;
            defend(hit);
            const float near_x = fight.monsters[0].unit.x;
            if (alone) fight.monsters[0].unit.x = near_x + 30.f;   // nothing in reach for the second hand
            const int life = fight.monsters[0].hit_points;
            const bool came = next_event();
            assert(came);
            if (alone) fight.monsters[0].unit.x = near_x;
            const bool landed = fight.monsters[0].hit_points < life;
            if (!alone && landed != hit) return false;
            assert(!alone || !landed);
            assert(charges() == row.charges[std::size_t(event)]);
        }
        finish();
        return true;
    };

    for (std::size_t index = 0; index < std::size(kCases); ++index) {
        bool reached = false;
        for (int retry = 0; retry < kTries && !reached; ++retry)
            reached = attempt(kCases[index], std::uint32_t(index * kTries + std::size_t(retry)) * 7919U + 1U);
        if (!reached) std::printf("row %zu never came out\n", index);
        assert(reached);
    }

    // A swing at a target gone out of reach, or no foe any more, when the first hand strikes: the charge of the blow
    // before goes on, and the flag goes off (FUN_0057ec10 answers 0), so the second hand's do puts none on.
    level = 20;
    for (const bool converted : { false, true }) {
        bool reached = false;
        for (std::uint32_t seed = 1; seed < kTries && !reached; ++seed) {
            fight.new_game(0);
            actor.self_states.clear();
            actor.hit_records = {};
            actor.seed = d2d::rules::Rng{ seed };
            place(kLife);
            start();
            defend(true);
            const bool first = next_event(), second = next_event();
            assert(first && second);
            finish();
            if (!actor.frenzy_landed) continue;
            const int before = std::max(charges(), 0);
            start();
            auto& target = fight.monsters[0];
            const float near_x = target.unit.x;
            const auto align = target.align;
            if (converted) target.align = 2;
            else target.unit.x = near_x + 30.f;
            const bool lost = next_event();
            assert(lost && charges() == before + 1 && !actor.frenzy_landed);
            target.unit.x = near_x;
            target.align = align;
            const bool back = next_event();
            assert(back && charges() == before + 1);
            finish();
            reached = true;
        }
        assert(reached);
    }

    // The blow that kills the only monster: the second event still puts the charge on (the target is there, dead).
    level = 3;
    fight.new_game(0);
    actor.self_states.clear();
    bool killed = false;
    for (std::uint32_t seed = 1; seed < kTries && !killed; ++seed) {
        fight.new_game(0);
        actor.self_states.clear();
        actor.hit_records = {};
        actor.seed = d2d::rules::Rng{ seed };
        place(1);
        start();
        defend(true);
        const bool first = next_event();
        assert(first);
        if (fight.monsters[0].alive()) { finish(); continue; }
        killed = true;
        assert(charges() == -1);
        const bool second_event = next_event();
        assert(second_event);
        assert(charges() == 1);
        finish();
    }
    assert(killed);

    // The flag outlasts the state: after it has run out, the next do puts a charge on again, its own blow a miss.
    actor.self_states.clear();
    place(kLife);
    start();
    defend(false);
    const bool again = next_event();
    assert(again);
    assert(charges() == 1);
    // A new game forgets the blow.
    finish();
    fight.new_game(0);
    actor.self_states.clear();
    place(kLife);
    start();
    defend(false);
    const bool fresh = next_event();
    assert(fresh);
    assert(charges() == -1);
    finish();

    // The same at a hostile player out of reach.
    fight.monsters.clear();
    auto& struck = world.add_player();
    struck.own_screen = true;
    world.act_as(struck);
    character.name = "Struck";
    world.take_character(character);
    struck.player.x = actor.player.x + 30.f;
    struck.player.y = actor.player.y;
    world.act_as(actor);
    actor.relations.add(actor.id, struck.id, false);
    struck.relations.add(struck.id, actor.id, false);
    actor.relations.set(actor.id, struck.id, d2d::rules::kRelationHostile, true);
    assert(fight.may_strike(struck));
    actor.swing_skill = frenzy;
    actor.attack_mon = -1;
    actor.attack_player = struck.id;
    actor.frenzy_landed = true;
    fight.hit(now);
    assert(!actor.frenzy_landed && struck.player_blows.empty());
    std::printf("OK: %zu rows of FUN_005d8e00\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::printf("test_frenzy_do: %s\n", error.what());
    return 1;
}
