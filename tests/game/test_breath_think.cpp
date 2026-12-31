// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A think filed under a breath runs when it comes due. Taunt's do (FUN_005d8570) drops the taunted monster's
// think events (type 2) and files one next frame (0x5d8728, 0x5d8741), the breath's events 0 and 1 not touched;
// the think (special AI 12, FUN_005e8340) starts a mode (FUN_005a7c20), which drops events 0 and 1
// (FUN_00553990), so the breath ends. A think that sets no mode (special 12 with no owner) leaves it going.
// A think and a re-run due the same frame run in filing order (FUN_005416b0 files at the bucket's tail,
// FUN_00541060 walks from the head): one filed first drops the re-run, one filed after leaves its flame.
// `--breath-order CASES` runs tools/emu/breath_order.py's cases, a `do calc3 due when mode` line each.
// Zero-MPQ regression test using d2d::test::TestData (made-up rows, so it runs in CI).

#include <ai.hpp>
#include <ai/units.hpp>
#include <case_input.hpp>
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
#include <fstream>
#include <istream>
#include <limits>
#include <stdexcept>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

// A breath and one think: its srvdofunc (95, or Imp Inferno's 126), its frames between runs, the frame the think
// comes due (from the first run's 0), when it's filed (0: before the first run; 1: after it; 2: as Taunt's do
// files one, before the run of the frame before it's due) and whether it starts a mode.
struct Order { int skill_do, calc3, due, when, mode; };

// A line of the case file, each number bounded; false at its end.
bool read_order(std::istream& input, Order& order) {
    if (!d2d::test::read_case(input, order.skill_do, order.calc3, order.due, order.when, order.mode)) return false;
    const bool imp = order.skill_do == 126 && order.calc3 == 3;      // FUN_005d1350: every 3 frames
    if ((order.skill_do != 95 && !imp) || order.calc3 < 1 || order.calc3 > 8 || order.due < 1 || order.due > 32
        || order.when < 0 || order.when > 2 || order.mode < 0 || order.mode > 1)
        throw std::invalid_argument("a case out of range");
    return true;
}

}  // namespace

// The made-up cases, or with --breath-order the oracle's case file.
int main(int argc, char** argv) try {
    constexpr int kZombieRow = 1, kBreathSkill = 10, kImpSkill = 11;
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    fixture.mon_level(1, 100, 10, 10, 10);
    auto& zombie = fixture.monster(kZombieRow, "zombie1");
    zombie.size = 1;
    zombie.can_walk = true;
    zombie.velocity = 4;
    data.mon_npc[std::size_t(kZombieRow)].shape = UnitShape::monster(1, false, false, false);
    // The higher row first: a later, higher one would move the rows from under a reference.
    auto& imp = fixture.skill(kImpSkill, "imp inferno");
    imp.srvdofunc = d2d::rules::ServerDoFunction::kImpInferno;
    imp.srvmissilea = "flame";
    imp.clt_do_func = 71;                                        // its client lays its own (test_state_shows)
    imp.calc[1].code = { { d2d::rules::Calc::Const, 10 } };
    auto& breath = fixture.skill(kBreathSkill, "mon inferno sentry");
    breath.srvdofunc = d2d::rules::ServerDoFunction::kMonsterBreath;
    breath.calc[0].code = { { d2d::rules::Calc::Const, 10 } };
    breath.calc[1].code = { { d2d::rules::Calc::Const, 10 } };
    breath.calc[2].code = { { d2d::rules::Calc::Const, 3 } };
    breath.srvmissilea = "flame";
    auto& flame = data.missiles["flame"];
    flame.range = 10;
    flame.vel = 16;
    Level here;
    here.id = d2d::rules::level_ids::kBloodMoor;
    here.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    here.walk.assign(80 * 80, 0);
    const Crowd crowd;
    std::vector<Missile> shots;
    d2d::rules::Rng rng(7);
    constexpr std::uint32_t kNow = 40000;
    constexpr int kPlayer = -2;                                  // the player's Foe::id
    // A Zombie breathing (its run not due for 10 frames, its end 20 on), Taunt's do just done: special 12, the
    // player its path target, its think filed next frame at kNow; the player `player_x` away, or none (`chase`).
    const auto taunted = [&](float player_x, int chase) -> Monster {
        const auto row = data.monsters.by_id.find("zombie1");
        assert(row != data.monsters.by_id.end());
        std::array<Foe, 1> foes{};
        foes[0].x = player_x; foes[0].y = 6.1f; foes[0].id = kPlayer;
        d2d::rules::Rng spawn{ 0x5eed };
        std::vector<Monster> pack{ make_monster(data, int(row->second), 6.1f, 6.1f, spawn, 0) };
        auto& monster = pack[0];
        monster.aware = true;
        set_mode(data, monster, "SC", kNow - 5 * 40);
        monster.mode_until = std::numeric_limits<std::uint32_t>::max();   // the breath holds its mode
        monster.breath = breath.id;
        monster.breath_state = true;
        monster.breath_next = kNow + 10 * 40;
        monster.breath_until = kNow + 20 * 40;
        monster.special = 12;
        monster.chase = chase;
        monster.thought_ms = kNow - 5 * 40;
        monster.next_act = kNow;
        monster_update(data, here, monster, foes, rng, kNow, 0.04f, crowd, shots, pack);
        return std::move(monster);
    };
    // A Zombie whose breath's run is due at kNow, run a frame at a time to the think's due frame: the flames sent,
    // and whether it still breathes. A think that starts a mode is special 12's with the player its path target;
    // one that sets none is special 12's with no owner (the flames then aimed at its path's point).
    const auto run_order = [&](const Order& order) {
        const auto row = data.monsters.by_id.find("zombie1");
        assert(row != data.monsters.by_id.end());
        std::array<Foe, 1> foes{};
        foes[0].x = 9.1f; foes[0].y = 6.1f; foes[0].id = kPlayer;
        d2d::rules::Rng spawn{ 0x5eed };
        std::vector<Monster> pack{ make_monster(data, int(row->second), 6.1f, 6.1f, spawn, 0) };
        auto& monster = pack[0];
        monster.aware = true;
        set_mode(data, monster, "SC", kNow - 5 * 40);
        monster.mode_until = std::numeric_limits<std::uint32_t>::max();
        monster.breath = order.skill_do == 95 ? kBreathSkill : kImpSkill;
        breath.calc[2].code = { { d2d::rules::Calc::Const, order.calc3 } };
        monster.breath_state = true;
        monster.breath_next = kNow;
        monster.breath_until = kNow + 100 * 40;
        monster.special = 12;
        monster.chase = order.mode ? kPlayer : -1;
        monster.unit.goal_x = foes[0].x; monster.unit.goal_y = foes[0].y;
        monster.thought_ms = kNow - 5 * 40;
        const std::uint32_t due = kNow + std::uint32_t(order.due) * 40;
        monster.next_act = order.when == 0 ? due : monster.thought_ms;
        std::vector<Missile> flames;
        for (int frame = 0; frame <= order.due; ++frame) {
            const std::uint32_t now = kNow + std::uint32_t(frame) * 40;
            // Taunt's do (fight/strike.cpp): the think re-filed for the next frame, the older place gone.
            if (order.when == 2 && frame == order.due - 1) { monster.next_act = now + 40; monster.scheduled_older_think_ms.reset(); }
            monster_update(data, here, monster, foes, rng, now, 0.04f, crowd, flames, pack);
            if (order.when == 1 && frame == 0) monster.next_act = due;
        }
        for (const auto& sent : flames) assert(sent.unseen == (order.skill_do == 126));
        return std::pair{ int(flames.size()), int(monster.breath >= 0) };
    };
    if (argc == 3 && std::string_view(argv[1]) == "--breath-order") {
        std::ifstream cases(argv[2]);
        if (!cases) throw std::runtime_error("no case file");
        int count = 0;
        for (Order order{}; count < d2d::test::kMaxCases && read_order(cases, order); ++count) {
            const auto [sent, breathing] = run_order(order);
            std::printf("%d %d %d %d %d | %d %d\n", order.skill_do, order.calc3, order.due, order.when, order.mode, sent, breathing);
        }
        if (!count) throw std::runtime_error("no cases");
        return 0;
    }
    if (argc != 1) throw std::invalid_argument("usage: test_breath_think [--breath-order CASES]");
    // The think filed before the run it's due with: its mode drops that run; one setting no mode leaves it.
    assert((run_order({ 95, 3, 3, 0, 1 }) == std::pair{ 1, 0 }));
    assert((run_order({ 95, 3, 3, 0, 0 }) == std::pair{ 2, 1 }));
    assert((run_order({ 126, 3, 3, 0, 1 }) == std::pair{ 1, 0 }));
    // Filed after the run's filing (after the first run; Taunt's, the frame before): the flame, then the think.
    assert((run_order({ 95, 3, 3, 1, 1 }) == std::pair{ 2, 0 }));
    assert((run_order({ 95, 3, 3, 2, 1 }) == std::pair{ 2, 0 }));
    // calc3 1: Taunt's think is filed before the run of its frame files the next, so it goes first.
    assert((run_order({ 95, 1, 3, 2, 1 }) == std::pair{ 3, 0 }));
    const Monster walking = taunted(9.1f, kPlayer);
    assert(walking.mode == "WL" && walking.breath < 0);          // its think walked it at the caster: the breath ended
    const Monster alone = taunted(9.1f, -1);
    assert(alone.special == 0 && alone.mode == "SC" && alone.breath >= 0);   // no owner: no mode set, the breath goes on
    std::puts("OK: a think filed under a breath runs; its mode start ends the breath, one that sets none leaves it");
    std::puts("OK: a think and a breath's run due the same frame go in filing order");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_breath_think: %s\n", error.what());
    return 1;
}
