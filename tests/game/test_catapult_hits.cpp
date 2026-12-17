// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A monster missile's hit functions that send more missiles (MissMode.cpp): hit 38's star (the
// catapults' charged ball, FUN_005ac0a0 -> FUN_0056d4e0). The star's offsets are game.exe's own,
// run by tools/emu/missile_star_burst.py --inc (tests/star_burst_cases.inc). No game data: rows
// typed in.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <missile_flight.hpp>
#include <missile_hits.hpp>
#include <rules.hpp>

#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>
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
    assert(d2d::rules::star_offsets(41).empty());
    assert(d2d::rules::star_offsets(4).size() == 12);   // the charged ball at level 1: two pairs, then each arm's last
}

void counts_and_ways() {
    assert(d2d::rules::burst_count(1, 4, 2, std::nullopt) == 4);
    assert(d2d::rules::burst_count(3, 4, 2, std::nullopt) == 8);
    assert(d2d::rules::burst_count(2, 0, 0, 25) == 25);            // the spike ball: its calc4
    assert(d2d::rules::burst_count(2, 0, 0, -3) == 1);
    assert(!d2d::rules::burst_count(2, 0, 0, std::nullopt));        // no skill: nothing sent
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

}  // namespace

int main() try {
    star_matches_game();
    counts_and_ways();
    charged_ball();
    std::puts("OK: hit 38 sends what game.exe's do");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_catapult_hits: %s\n", error.what());
    return 1;
}
