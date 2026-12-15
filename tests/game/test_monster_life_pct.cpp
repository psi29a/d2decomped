// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock game.exe 1.14d FUN_00621f20 whole-HP life percentage:
//   (life_fine() >> 8) * 100 / (max_life_fine() >> 8) (0 when max whole HP <= 0).
// Verifies Monster::life_pct() against 184 oracle cases and end-to-end
// monster_update() feeding of input.life_pct and input.self_life_pct.
// Zero-MPQ regression test using d2d::test::TestData.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <test_data.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct LifePctCase {
    int cur_fine;
    int max_fine;
    int want_pct;
    const char* name;
};

constexpr LifePctCase kCases[] = {
#include "../monster_life_pct_cases.inc"
};

constexpr int kMapTiles = 30;
constexpr int kOriginX = 50;
constexpr int kOriginY = 50;
constexpr int kFoeX = 60;

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }

void apply_fine_hp(Monster& unit, int cur_fine, int max_fine) {
    unit.stats.hit_points = int((std::int64_t(max_fine) + 255) >> 8);
    unit.max_life_frac = int(std::int64_t(unit.stats.hit_points) * 256 - max_fine);
    unit.set_life_fine(cur_fine);
}

Level make_level() {
    Level level;
    level.id = d2d::rules::level_ids::kChaosSanctuary;
    level.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
    level.walk.assign(std::size_t(kMapTiles * 5 * kMapTiles * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });
    return level;
}

std::array<Foe, 1> make_foes() {
    std::array<Foe, 1> foes{};
    foes[0].x = subtile_center(kFoeX);
    foes[0].y = subtile_center(kOriginY);
    foes[0].size = 2;
    foes[0].alive = true;
    foes[0].threat = 14;
    return foes;
}

void test_input_life_pct_abyss_knight(const Level& level, const Crowd& crowd) {
    constexpr int kSkill2 = 220;
    auto run = [&](int cur_fine, int max_fine) {
        d2d::test::TestData fixture;
        fixture.mon_level(1, 100, 10, 10, 10);
        fixture.skill(kSkill2, "ArmorSkill");
        fixture.data.mon_seqs["S1"] = { { "S1", 0, 1 } };

        auto& knight = fixture.monster(10, "doomknight2");
        knight.ai_name = "AbyssKnight";
        knight.size = 2;
        knight.can_walk = true;
        knight.velocity = 4;
        knight.skill[1] = "ArmorSkill";
        knight.sk_mode[1] = "S1";
        knight.diff[0].aidist = 40;
        // aip[0] = 50 -> cast Skill2 only while input.life_pct < 50; aip[1] = 100% chance.
        knight.diff[0].aip = { 50, 100, 0, 15, 0, 10, 0, 0 };

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        Monster self = make_monster(fixture.data, 10, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;
        apply_fine_hp(self, cur_fine, max_fine);

        auto foes = make_foes();
        std::vector<Missile> shots;
        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        monster_update(fixture.data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        return pack[0].skill;
    };

    // 12799 fine -> whole 49/100 (49% < 50), whereas rounded-up hit_points is 50 (50% not < 50).
    const int below = run(12799, 25600);
    const int exact = run(12800, 25600);
    // Sub-point max HP (255 fine -> max_hp = 0) yields 0% (< 50), whereas hit_points / max_hp would give 100%.
    const int subpoint_max = run(255, 255);
    assert(below == kSkill2);
    assert(exact != kSkill2);
    assert(subpoint_max == kSkill2);
}

void test_self_life_pct_succubus(const Level& level, const Crowd& crowd) {
    constexpr int kSkill2 = 221;
    auto run = [&](int cur_fine, int max_fine) {
        d2d::test::TestData fixture;
        fixture.mon_level(1, 100, 10, 10, 10);
        fixture.skill(kSkill2, "DefenseCurse");
        fixture.data.mon_seqs["S1"] = { { "S1", 0, 1 } };

        auto& succ = fixture.monster(11, "succubus1");
        succ.ai_name = "Succubus";
        succ.size = 2;
        succ.can_walk = true;
        succ.velocity = 4;
        succ.skill[1] = "DefenseCurse";
        succ.sk_mode[1] = "S1";
        succ.diff[0].aidist = 40;
        // aip[2]=100% cast roll, aip[3]=30 reach, aip[7]=50 -> cast Skill2 only while self_life_pct <= 50.
        succ.diff[0].aip = { 0, 0, 100, 30, 15, 15, 100, 50 };

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        Monster self = make_monster(fixture.data, 11, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;
        apply_fine_hp(self, cur_fine, max_fine);

        auto foes = make_foes();
        std::vector<Missile> shots;
        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        monster_update(fixture.data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        return pack[0].skill;
    };

    // 13055 fine -> whole 50/100 (50% <= 50), whereas rounded-up hit_points is 51 (51% not <= 50).
    const int below = run(13055, 25600);
    const int above = run(13056, 25600);
    assert(below == kSkill2);
    assert(above != kSkill2);
}

}   // namespace

int main() try {
    std::ptrdiff_t checked = 0;
    for (const auto& row : kCases) {
        Monster unit;
        apply_fine_hp(unit, row.cur_fine, row.max_fine);
        const int got = unit.life_pct();
        if (got != row.want_pct) {
            std::fprintf(stderr, "MISMATCH %s: cur=%d max=%d want=%d got=%d\n",
                         row.name, row.cur_fine, row.max_fine, row.want_pct, got);
            return 1;
        }
        ++checked;
    }
    assert(checked == std::ssize(kCases));

    const Level level = make_level();
    const Crowd crowd;
    test_input_life_pct_abyss_knight(level, crowd);
    test_self_life_pct_succubus(level, crowd);

    std::printf("test_monster_life_pct: ok (%td cases)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monster_life_pct: %s\n", error.what());
    return 1;
}
