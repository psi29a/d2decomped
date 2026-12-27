// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d charge-up release verification (Issue #1271):
// replays frozen oracle outputs from tools/emu/charge_releases.py
// (tests/charge_releases_cases.inc) and regression-tests Fight::prg fixes:
// - clamping charge count to [1, 3] and removing the bogus prgcalc[0] fallback
// - kReleaseSpread (do 41) stepping seed before missing-missile return and
//   firing 0 missiles when prgcalc <= 0 (no fallback to prgcalc[0]/aurarange)
// - kReleaseAtTarget (do 40) returning early when lvl <= 0
// - kReleaseScatter (do 39) falling back to aurarange (not prgcalc[0]) and
//   firing 0 missiles when radius <= 0
// - kReleaseMissileAtUnits (do 37/143) falling back to aurarange (not prgcalc[0])
// Zero-MPQ test using d2d::test::TestData.

#include <ai/units.hpp>
#include <character.hpp>
#include <d2s.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <missiles.hpp>
#include <monsters.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <optional>
#include <utility>
#include <vector>

using namespace d2d::game;
using d2d::rules::Calc;
using d2d::rules::Rng;
using d2d::rules::ServerDoFunction;

namespace {

#include "../charge_releases_cases.inc"

constexpr std::uint32_t kNowMs = 1000;

Calc make_const(int value) {
    Calc calc;
    calc.code = { { Calc::Const, value } };
    return calc;
}

void add_missile(GameData& data, const char* name, int id, int range = 20, int vel = 12) {
    GameData::MissileInfo info;
    info.name = name;
    info.id = id;
    info.range = range;
    info.vel = vel;
    info.hitshift = 8;
    data.missiles.emplace(name, std::move(info));
}

std::optional<std::pair<int, int>> find_target_for_dir64(int start_x, int start_y, int want_dir) {
    for (int dy = -20; dy <= 20; ++dy) {
        for (int dx = -20; dx <= 20; ++dx) {
            if (dx == 0 && dy == 0) continue;
            if (d2d::rules::direction64(start_x, start_y, start_x + dx, start_y + dy) == want_dir)
                return std::pair{ start_x + dx, start_y + dy };
        }
    }
    return std::nullopt;
}

void clear_shots(Fight& fight) {
    fight.missiles.clear();
    fight.pending.clear();
}

}  // namespace

int main() try {
    d2d::test::TestData test;
    add_missile(test.data, "mis_a", 20, 100, 12);
    add_missile(test.data, "mis_b", 21, 100, 12);
    add_missile(test.data, "mis_c", d2d::rules::kReleaseHopMissile, 100, 12);

    auto& hop_skill = test.skill(d2d::rules::kReleaseHopSkill, "HopSkill");
    hop_skill.par[1] = 4;  // release_ring_hops -> 5

    Level open;
    open.id = 1;
    open.ds1 = d2d::ds1::Map(40, 40, 1, 1);
    open.walk.assign(std::size_t(40 * 5) * std::size_t(40 * 5), std::uint16_t(0));
    open.rooms.push_back({ .x = 0, .y = 0, .width = 40, .height = 40 });

    World world(&test.data, -1, -1);
    Character hero;
    hero.character_class = d2d::d2s::kAssassin;
    hero.name = "Assassin";
    world.enter(hero);
    world.level = &open;
    world.fight.enter(&open);
    auto& fight = world.fight;

    int replayed = 0;

    // 1. Replay frozen ring cases (0x4f2b20 / 0x4f2dd0) through Fight::prg.
    for (const auto& row : kRingCases) {
        auto& skill = test.skill(10, "Ring");
        skill.srvmissilea = "mis_a";
        skill.prgcalc = { make_const(row.step), make_const(row.step), make_const(row.step) };
        skill.aurarange = make_const(0);
        clear_shots(fight);
        Rng seed{ 42 };
        fight.prg(skill, ServerDoFunction::kReleaseMissileAtUnits, 1, 3, 20.f, 20.f, kNowMs, seed);
        assert(int(fight.pending.size()) == row.count);
        for (const auto& shot : fight.pending) {
            assert(shot.hops == row.hops);
            // Path callbacks cap missile lifetime to 77 frames (0x4d).
            assert(shot.dies == kNowMs + 77u * 40u);
        }
        ++replayed;
    }

    // 2. Replay frozen nova case count (0x4c70d0) through Fight::prg.
    //    Client-only diabfire flags toggle (0x4000) is verified by tools/emu/charge_releases.py.
    for (const auto& row : kNovaCases) {
        if (row.row != 10) continue;
        auto& skill = test.skill(11, "Nova");
        skill.srvmissilea = "mis_a";
        clear_shots(fight);
        Rng seed{ 42 };
        fight.prg(skill, ServerDoFunction::kReleaseNova, 1, 5, 20.f, 20.f, kNowMs, seed);
        assert(int(fight.missiles.size()) == row.count);
        ++replayed;
    }

    // 3. Replay frozen wobble_path_cb (0x4f2be0) checkpoints through rules::wobble_route.
    for (const auto& row : kWobbleCases) {
        const auto target = find_target_for_dir64(row.start_x, row.start_y, row.init_dir);
        assert(target.has_value());
        Rng own{ row.seed_low };
        const auto pts = d2d::rules::wobble_route(row.start_x, row.start_y, target->first, target->second, row.frames, own);
        assert(int(pts.size()) == row.frames);
        assert(pts.front().first == row.p0x && pts.front().second == row.p0y);
        assert(pts[15].first == row.p15x && pts[15].second == row.p15y);
        assert(pts.back().first == row.last_x && pts.back().second == row.last_y);
        ++replayed;
    }

    // 4. Replay frozen spread_launch (0x4f3290) offsets including (0, 0) -> (20, 0).
    std::size_t idx = 0;
    while (idx < std::size(kSpreadCases)) {
        const auto seed_low = kSpreadCases[idx].seed_low;
        const int count = kSpreadCases[idx].count;
        Rng spread{ seed_low };
        for (int k = 0; k < count; ++k, ++idx) {
            const auto& row = kSpreadCases[idx];
            assert(row.seed_low == seed_low);
            const auto [dx, dy] = d2d::rules::release_spread_offset(spread);
            assert(dx == row.dx && dy == row.dy);
            assert(spread.low == row.way_seed);
            ++replayed;
        }
    }

    // 5. Replay server charge missile pick (0x5d3cf0) for counts 0, 1, 2, 3, 5 via Fight::prg.
    //    Client-only rows (clt_prgcalc, diabfire flags, bad-state/stat) are verified in charge_releases.py.
    {
        auto& skill = test.skill(12, "Pick");
        skill.srvmissilea = "mis_a";
        skill.srvmissileb = "mis_b";
        skill.srvmissilec = "";  // matches -1 in srv_pick_cnt3 / srv_pick_cnt5
        for (const auto& row : kSrvPickCases) {
            if (row.skill != 1 || !row.has_state) continue;
            clear_shots(fight);
            Rng seed{ 5 };
            fight.prg(skill, ServerDoFunction::kReleaseAtTarget, row.count, 1, 20.f, 20.f, kNowMs, seed);
            if (row.want < 0) {
                assert(fight.pending.empty());
            } else {
                assert(fight.pending.size() == 1);
                assert(fight.pending[0].info->id == row.want);
            }
            ++replayed;
        }
    }

    // 6. Regression: kReleaseSpread steps seed before missing-missile return and fires 0 when prgcalc <= 0.
    {
        auto& skill = test.skill(20, "Spread");
        skill.srvmissilea = "mis_a";
        skill.srvmissileb = "mis_b";
        skill.srvmissilec = "";  // missing missile on charge 3
        skill.prgcalc = { make_const(5), make_const(0), make_const(3) };
        skill.aurarange = make_const(4);

        // Missing missile still steps seed once.
        clear_shots(fight);
        Rng seed{ 19 }, stepped{ 19 };
        static_cast<void>(stepped.next());
        fight.prg(skill, ServerDoFunction::kReleaseSpread, 3, 1, 20.f, 20.f, kNowMs, seed);
        assert(fight.pending.empty());
        assert(seed.low == stepped.low && seed.high == stepped.high);

        // prgcalc[1] == 0 fires 0 missiles (NO fallback to prgcalc[0] = 5 or aurarange = 4).
        clear_shots(fight);
        Rng seed0{ 19 }, stepped0{ 19 };
        static_cast<void>(stepped0.next());
        fight.prg(skill, ServerDoFunction::kReleaseSpread, 2, 1, 20.f, 20.f, kNowMs, seed0);
        assert(fight.pending.empty());
        assert(seed0.low == stepped0.low && seed0.high == stepped0.high);

        // Count 0 clamps to charge 1 (prgcalc[0] = 5) without OOB.
        clear_shots(fight);
        Rng seed_c0{ 77 };
        fight.prg(skill, ServerDoFunction::kReleaseSpread, 0, 1, 20.f, 20.f, kNowMs, seed_c0);
        assert(fight.pending.size() == 5);

        // Count 5 clamps to charge 3 (prgcalc[2] = 3) with seed stepped once.
        skill.srvmissilec = "mis_a";
        clear_shots(fight);
        Rng seed_c5{ 77 }, stepped_c5{ 77 };
        static_cast<void>(stepped_c5.next());
        fight.prg(skill, ServerDoFunction::kReleaseSpread, 5, 1, 20.f, 20.f, kNowMs, seed_c5);
        assert(fight.pending.size() == 3);
        assert(seed_c5.low == stepped_c5.low && seed_c5.high == stepped_c5.high);
    }

    // 7. Regression: kReleaseAtTarget requires lvl > 0.
    {
        auto& skill = test.skill(21, "AtTarget");
        skill.srvmissilea = "mis_a";
        clear_shots(fight);
        Rng seed{ 9 };
        fight.prg(skill, ServerDoFunction::kReleaseAtTarget, 1, 0, 20.f, 20.f, kNowMs, seed);
        assert(fight.pending.empty());
        fight.prg(skill, ServerDoFunction::kReleaseAtTarget, 1, 1, 20.f, 20.f, kNowMs, seed);
        assert(fight.pending.size() == 1);
    }

    // 8. Regression: kReleaseScatter uses aurarange (not prgcalc[0]) when prgcalc[clamped - 1] == 0,
    //    and fires 0 missiles when radius <= 0.
    {
        auto& skill = test.skill(22, "Scatter");
        skill.srvmissilea = "mis_a";
        skill.srvmissileb = "mis_a";
        skill.srvmissilec = "mis_a";
        skill.prgcalc = { make_const(9), make_const(0), make_const(-4) };
        skill.aurarange = make_const(2);

        clear_shots(fight);
        Rng seed{ 123 };
        fight.prg(skill, ServerDoFunction::kReleaseScatter, 2, 1, 20.f, 20.f, kNowMs, seed);
        // aurarange = 2 -> 3 of 4 tries land for seed 123 (would fire up to 81 if prgcalc[0] = 9 leaked in, or 0 if fallback dropped).
        assert(fight.missiles.size() == 3);

        clear_shots(fight);
        Rng neg_seed{ 123 };
        fight.prg(skill, ServerDoFunction::kReleaseScatter, 3, 1, 20.f, 20.f, kNowMs, neg_seed);
        assert(fight.missiles.empty());
    }

    // 9. Regression: kReleaseMissileAtUnits falls back to aurarange (not prgcalc[0]) when prgcalc == 0.
    {
        auto& skill = test.skill(23, "RingFallback");
        skill.srvmissilea = "mis_a";
        skill.srvmissileb = "mis_a";
        skill.srvmissilec = "mis_a";
        skill.prgcalc = { make_const(32), make_const(0), make_const(0) };
        skill.aurarange = make_const(16);

        clear_shots(fight);
        Rng seed{ 11 };
        fight.prg(skill, ServerDoFunction::kReleaseMissileAtUnits, 3, 1, 20.f, 20.f, kNowMs, seed);
        // step 16 -> 4 missiles (would be 2 if prgcalc[0] = 32 leaked in).
        assert(fight.pending.size() == 4);
    }

    // 10. Regression: kReleaseMissileAtUnitsSecondScan hops only on missile row 0x238.
    {
        auto& skill = test.skill(24, "WobbleHops");
        skill.srvmissilea = "mis_a";
        skill.srvmissileb = "mis_c";  // row 0x238
        skill.prgcalc = { make_const(16), make_const(16), make_const(16) };

        clear_shots(fight);
        Rng seed{ 13 };
        fight.prg(skill, ServerDoFunction::kReleaseMissileAtUnitsSecondScan, 1, 1, 20.f, 20.f, kNowMs, seed);
        assert(fight.pending.size() == 4);
        for (const auto& shot : fight.pending) assert(shot.hops == 0);

        clear_shots(fight);
        fight.prg(skill, ServerDoFunction::kReleaseMissileAtUnitsSecondScan, 2, 1, 20.f, 20.f, kNowMs, seed);
        assert(fight.pending.size() == 4);
        for (const auto& shot : fight.pending) {
            assert(shot.hops == 5);
            assert(!shot.route.empty());
        }
    }

    // Note: kCltPrgCalcCases (11 rows), diabfire client flag toggle (1 row), and srv_pick
    // noncharge/nostate/badstate/badstat rows (4 rows) are client-hook-only and verified directly
    // by tools/emu/charge_releases.py.
    std::printf("OK: replayed %d oracle cases + 5 Fight::prg regression groups (16 client/hook-only dump rows covered by charge_releases.py)\n", replayed);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_charge_releases: %s\n", error.what());
    return 1;
}
