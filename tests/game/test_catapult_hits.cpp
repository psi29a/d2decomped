// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A monster missile's hit functions that send more missiles (MissMode.cpp): hit 14's fires (the catapults' meteor,
// FUN_005aabb0 -> FUN_005aaa90), hit 25's ring of eight
// (pantherpotgreen, FUN_005ab820 -> FUN_005ab700), hit 38's star (the catapults' charged ball,
// FUN_005ac0a0 -> FUN_0056d4e0), hit 40's scatter (the spike ball, FUN_005ac250 -> FUN_005d5bf0) and
// hit 36's spike on the ground (FUN_005abf70). The star's offsets and the scatter's spots are
// game.exe's own, run by tools/emu/missile_star_burst.py --inc and tools/emu/scatter_targets.py
// --inc (tests/*_cases.inc). No game data: rows typed in.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <missile_flight.hpp>
#include <missile_hits.hpp>
#include <missiles.hpp>
#include <monsters.hpp>
#include <rules.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <optional>
#include <span>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct StarRow {
    int count, index, offset_x, offset_y;
};

constexpr StarRow kStar[] = {
#include "../star_burst_cases.inc"
};

// FUN_005d5bf0's targets, run by tools/emu/scatter_targets.py --inc; x and y -1: none sent.
struct ScatterRow {
    int case_index, start_x, start_y, target_x, target_y, count, radius, spot_x, spot_y;
};

constexpr ScatterRow kScatter[] = {
#include "../scatter_targets_cases.inc"
};

bool close_to(float got, float want) { return std::abs(got - want) < 0.001f; }

void update(const Level& level, std::vector<Missile>& missiles, std::span<Foe> foes, std::uint32_t now_ms) {
    d2d::rules::Rng rng(7);
    missiles_update(level, missiles, foes, rng, now_ms, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                    [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {});
}

void update(const Level& level, std::vector<Missile>& missiles, std::uint32_t now_ms) {
    std::array<Foe, 1> foes{};
    foes[0].x = foes[0].y = 30.f;
    update(level, missiles, foes, now_ms);
}

// FUN_0056d4e0, every count its guard lets through, as game.exe made them; none past 40.
void star_matches_game() {
    for (int count = 1; count <= 40; ++count) {
        const auto made = d2d::rules::star_offsets(count);
        std::size_t rows = 0;
        for (const auto& row : kStar) {
            if (row.count != count) continue;
            assert(std::size_t(row.index) < made.size());
            assert(made[std::size_t(row.index)] == std::pair(row.offset_x, row.offset_y));
            ++rows;
        }
        assert(rows == made.size());
    }
    const auto past_guard = d2d::rules::star_offsets(41);
    assert(past_guard.empty());
    const auto level_one = d2d::rules::star_offsets(4);
    assert(level_one.size() == 12);   // the charged ball at level 1: two pairs, then each arm's last
}

void counts_and_ways() {
    const auto first = d2d::rules::burst_count(1, 4, 2, std::nullopt), third = d2d::rules::burst_count(3, 4, 2, std::nullopt);
    assert(first == 4 && third == 8);
    const auto from_calc = d2d::rules::burst_count(2, 0, 0, 25), floored = d2d::rules::burst_count(2, 0, 0, -3);
    assert(from_calc == 25 && floored == 1);                        // the spike ball: its calc4, at least 1
    const auto no_skill = d2d::rules::burst_count(2, 0, 0, std::nullopt);
    assert(!no_skill);                                              // no skill: nothing sent
    const auto every = d2d::rules::eight_ways(1), unset = d2d::rules::eight_ways(0), third_way = d2d::rules::eight_ways(3);
    assert(every.size() == 8 && unset == every);
    assert(every.front() == std::pair(0, 2) && every[3] == std::pair(2, -2));
    assert(third_way == (d2d::rules::SubtileOffsets{ { 0, 2 }, { 2, -2 }, { -2, 0 } }));
}

// FUN_005d5bf0: the seed set to {target x, 666}; one at the target for a count under 2 or a radius
// under 2; else x then y as rand(2r) + target - r, each kept 2 subtiles or more from the start.
void scatter() {
    d2d::rules::Rng seed{ 99 };
    const auto one = d2d::rules::scatter_targets(seed, { 100, 100 }, { 101, 101 }, 1, 5);
    assert(one == (d2d::rules::SubtileOffsets{ { 101, 101 } }));
    assert(seed.low == 101 && seed.high == 666);
    const auto narrow = d2d::rules::scatter_targets(seed, { 100, 100 }, { 101, 101 }, 20, 1);
    assert(narrow == (d2d::rules::SubtileOffsets{ { 101, 101 } }));
    const auto sent = d2d::rules::scatter_targets(seed, { 100, 100 }, { 101, 101 }, 20, 5);
    d2d::rules::Rng want{ 101 };
    d2d::rules::SubtileOffsets kept;
    for (int draw = 0; draw < 20; ++draw) {
        const int spot_x = want(10) + 96, spot_y = want(10) + 96;
        if ((spot_x - 100) * (spot_x - 100) + (spot_y - 100) * (spot_y - 100) >= 4) kept.emplace_back(spot_x, spot_y);
    }
    assert(sent == kept && sent.size() < 20);   // 20 draws: some land within 2 of the start
    for (const auto& [spot_x, spot_y] : sent) assert(spot_x >= 96 && spot_x <= 105 && spot_y >= 96 && spot_y <= 105);
    // game.exe's own, case by case.
    std::size_t row = 0, cases = 0;
    while (row < std::size(kScatter)) {
        const auto& first = kScatter[row];
        d2d::rules::Rng any{ 0x12345678 };
        const auto got = d2d::rules::scatter_targets(any, { first.start_x, first.start_y }, { first.target_x, first.target_y }, first.count, first.radius);
        d2d::rules::SubtileOffsets want_spots;
        for (; row < std::size(kScatter) && kScatter[row].case_index == first.case_index; ++row)
            if (kScatter[row].spot_x >= 0) want_spots.emplace_back(kScatter[row].spot_x, kScatter[row].spot_y);
        assert(got == want_spots);
        ++cases;
    }
    assert(cases >= 300);
}

Level open_level() {
    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);          // 80 x 80 subtiles, nothing blocked
    open.walk.assign(80 * 80, 0);
    return open;
}

Missile at_end(const GameData::MissileInfo& info, float x, float y, int owner) {
    Missile missile;
    missile.owner = owner;
    missile.info = &info;
    missile.x = x; missile.y = y;
    missile.born = 0; missile.dies = 400;
    missile.level = 1;
    return missile;
}

// Hit 38 run out: its count's star of HitSubMissile1 from its subtile, each wandering (bolt 0);
// none without an owner (FUN_00552fd0) or a count.
void charged_ball() {
    const Level open = open_level();
    GameData::MissileInfo bolt;
    bolt.range = 20; bolt.vel = 12;
    GameData::MissileInfo ball;
    ball.hit_func = 38; ball.hit_par1 = 4; ball.hit_par2 = 2;
    ball.hit_sub_info = &bolt;
    Missile made = at_end(ball, 4.1f, 4.3f, 7);               // subtile (20, 21)
    made.hit_count = 4;
    std::vector<Missile> missiles{ std::move(made) };
    update(open, missiles, 400);
    const auto star = d2d::rules::star_offsets(4);
    assert(missiles.size() == star.size());
    for (std::size_t index = 0; index < star.size(); ++index) {
        const auto& sent = missiles[index];
        assert(sent.info == &bolt && sent.bolt == 0 && sent.owner == 7 && sent.aim_at);
        assert(close_to(sent.x, 20.5f / 5) && close_to(sent.y, 21.5f / 5));
        assert(close_to(sent.aim_at->first, (float(20 + star[index].first) + 0.5f) / 5));
        assert(close_to(sent.aim_at->second, (float(21 + star[index].second) + 0.5f) / 5));
    }
    Missile ownerless = at_end(ball, 4.1f, 4.3f, -1);
    ownerless.hit_count = 4;
    missiles = { std::move(ownerless) };
    update(open, missiles, 400);
    assert(missiles.empty());
    missiles = { at_end(ball, 4.1f, 4.3f, 7) };                // no count (no skill to give one)
    update(open, missiles, 400);
    assert(missiles.empty());
}

// Hit 40 run out: rules::scatter_targets round the subtile it aims at, on its own seed; each spike
// from its spot, its Range the frames to get there (FUN_0056ee90); then hit 36 with no unit lays
// the spike on the ground where one comes down.
void spike_ball() {
    const Level open = open_level();
    GameData::MissileInfo ground;
    ground.range = 180;
    GameData::MissileInfo air;
    air.range = 50; air.vel = 12;
    air.hit_func = 36;
    air.hit_sub_info = &ground;
    GameData::MissileInfo ball;
    ball.hit_func = 40;
    ball.hit_sub_info = &air;
    Missile made = at_end(ball, 8.1f, 8.3f, 7);               // subtile (40, 41)
    made.aim_at = std::pair{ 8.3f, 8.5f };                    // a subtile on (FUN_0056ede0's spot + (1, 1))
    made.hit_count = 20;
    std::vector<Missile> missiles{ std::move(made) };
    update(open, missiles, 400);
    d2d::rules::Rng seed{};
    const auto spots = d2d::rules::scatter_targets(seed, { 40, 41 }, { 41, 42 }, 20, 5);
    assert(!spots.empty() && missiles.size() == spots.size());
    const int velocity = d2d::rules::missile_velocity(12, 0, 1);
    for (std::size_t index = 0; index < spots.size(); ++index) {
        const auto& spike = missiles[index];
        const int off_x = spots[index].first - 40, off_y = spots[index].second - 41;
        assert(spike.info == &air && spike.aim_at && close_to(spike.x, 40.5f / 5) && close_to(spike.y, 41.5f / 5));
        assert(close_to(spike.aim_at->first, (float(spots[index].first) + 0.5f) / 5) && close_to(spike.aim_at->second, (float(spots[index].second) + 0.5f) / 5));
        const int apart = std::max(d2d::rules::ai_distance(off_x, off_y), 1);
        assert(spike.dies == 400 + std::uint32_t(std::max(int((std::int64_t(apart) << 16) / (std::int64_t(velocity) << 4)), 1)) * 40);
    }
    // A spike in the air run out: the one on the ground, where it is, owner or none.
    missiles = { at_end(air, 6.1f, 6.1f, -1) };
    update(open, missiles, 400);
    assert(missiles.size() == 1 && missiles[0].info == &ground && close_to(missiles[0].x, 6.1f) && missiles[0].dies == 400 + 180 * 40);
}

// Hit 14 run out: the blast, then a fire on each of the eighteen spots for its skill's frames, unseen where the client lays
// its own, each burning who stands in it; none with no skill or no owner.
void meteor_ball() {
    const Level open = open_level();
    GameData::MissileInfo fire;
    fire.range = 90; fire.srv_do = 5;
    fire.etype = 0; fire.emin = fire.emax = 7; fire.hitshift = 8;
    GameData::MissileInfo ball;
    ball.hit_func = 14; ball.clt_hit = 50;
    ball.hit_sub_info = &fire;
    Missile falling = at_end(ball, 6.1f, 6.1f, 7);            // subtile (30, 30)
    falling.owner_align = 0;
    falling.fire_frames = 53;
    std::vector<Missile> missiles{ falling };
    update(open, missiles, 400);
    assert(missiles.size() == std::size(d2d::rules::kMeteorFires));
    for (std::size_t index = 0; index < missiles.size(); ++index) {
        const auto& laid = missiles[index];
        const auto& [off_x, off_y] = d2d::rules::kMeteorFires[index];
        assert(laid.info == &fire && laid.unseen && laid.row && laid.dies == 400 + 53 * 40);
        assert(close_to(laid.x, (float(30 + off_x) + 0.5f) / 5) && close_to(laid.y, (float(30 + off_y) + 0.5f) / 5));
    }
    std::array<Foe, 1> foes{};
    foes[0].x = 32.5f / 5; foes[0].y = 28.5f / 5;             // in the first
    update(open, missiles, foes, 440);
    assert(foes[0].damage > 0);
    auto no_skill = falling, no_owner = falling;
    no_skill.fire_frames.reset(); no_owner.owner = -1;
    missiles = { std::move(no_skill), std::move(no_owner) };
    update(open, missiles, 400);
    assert(missiles.empty());
}

// Hit 25: on the foe it strikes, the ring from the foe's subtile and the pot ends; run out, from its
// own. Each cloud at Param1 << 7 (x 75 / 100), its Range on by (SubStop - SubStart) x (level - 1).
void green_pot() {
    const Level open = open_level();
    GameData::MissileInfo cloud;
    cloud.range = 60; cloud.param1 = 2;
    cloud.sub_loop = true; cloud.sub_start = 10; cloud.sub_stop = 19;
    GameData::MissileInfo pot;
    pot.hit_func = 25; pot.hit_par1 = 1; pot.collide_kill = true;
    pot.hit_sub_info = &cloud;
    Missile thrown = at_end(pot, 6.1f, 6.1f, 7);              // subtile (30, 30)
    thrown.level = 3;
    thrown.skill = 41;
    std::vector<Missile> missiles{ std::move(thrown) };
    update(open, missiles, 400);
    const auto ways = d2d::rules::eight_ways(1);
    assert(missiles.size() == ways.size());
    const float speed = missile_speed((2 << 7) * 75 / 100);
    for (std::size_t index = 0; index < ways.size(); ++index) {
        const auto& sent = missiles[index];
        assert(sent.info == &cloud && sent.level == 3 && sent.skill == 41 && sent.aim_at);
        assert(close_to(sent.aim_at->first, (float(30 + ways[index].first) + 0.5f) / 5) && close_to(sent.aim_at->second, (float(30 + ways[index].second) + 0.5f) / 5));
        assert(close_to(std::hypot(sent.velocity_x, sent.velocity_y), speed));
        assert(sent.dies == 400 + std::uint32_t(60 + 9 * 2) * 40);
    }
    // Into a foe at subtile (50, 50): the ring from there, and the pot is spent.
    std::array<Foe, 1> foes{};
    foes[0].x = foes[0].y = 10.1f;
    Missile flying = at_end(pot, 10.1f, 10.1f, 7);
    flying.dies = 100000;
    flying.owner_align = 0;
    missiles = { std::move(flying) };
    update(open, missiles, foes, 400);
    assert(missiles.size() == 8);
    assert(std::ranges::all_of(missiles, [](const Missile& sent) { return sent.aim_at && sent.x == 50.5f / 5; }));
    assert(close_to(missiles[0].aim_at->first, 50.5f / 5) && close_to(missiles[0].aim_at->second, 52.5f / 5));
}

}  // namespace

int main() try {
    star_matches_game();
    counts_and_ways();
    scatter();
    charged_ball();
    spike_ball();
    green_pot();
    meteor_ball();
    std::puts("OK: hits 14, 25, 36, 38 and 40 send what game.exe's do");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_catapult_hits: %s\n", error.what());
    return 1;
}
