// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The stat point (C->S 0x3a, FUN_0054bd10), skill point (0x3b, FUN_0054bd90)
// and drop gold (0x50, FUN_0054c800) rules against game.exe's own answers
// (tests/plrmsg_verbs_cases.inc, tools/emu/plrmsg_verbs.py). Made-up rows
// (test_data.hpp): no game data.

#include <d2s_items.hpp>
#include <points.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>

#include "../plrmsg_verbs_cases.inc"

using namespace d2d::game;

namespace {

// Each row's points spent on a stat, with the gains the oracle's CharStats row had.
void stat_points() {
    using namespace d2d::d2s;
    d2d::rules::ClassGains gains;
    gains.life_per_vit = 12;
    gains.stamina_per_vit = 4;
    gains.mana_per_energy = 6;
    constexpr std::array<int, 11> kIds{ kStr, kEne, kDex, kVit, kStatPts, kLife, kMaxLife, kMana, kMaxMana, kStamina, kMaxStamina };
    for (const auto& row : kStatRows) {
        Stats stats;
        const std::array<std::int64_t, 11> before{ 20, 25, 20, 15, row[2], 10240, 12800, 2560, 3840, 20480, 21760 };
        for (std::size_t at = 0; at < kIds.size(); ++at) stats.values[std::size_t(kIds[at])] = before[at];
        static_cast<void>(d2d::rules::spend_stat_points(stats, row[0], row[1], gains));
        for (std::size_t at = 0; at < kIds.size(); ++at) assert(stats.values[std::size_t(kIds[at])] == row[at + 3]);
    }
}

// Each row's skill (class skill 3, its prerequisite skill 1): whether a point goes in.
void skill_points() {
    using namespace d2d::d2s;
    d2d::rules::Tables tables;
    tables.class_skills[1].resize(8);
    for (const auto& row : kSkillRows) {
        auto& skill = tables.class_skills[1][3];
        skill = {};
        skill.req_level = row[0] < 1 ? 1 : row[0];
        if (row[1] > 0) skill.max_level = row[1];
        skill.req_stat[0] = row[6];
        skill.req[0] = row[7];
        skill.in_game = row[9] != 0;
        Stats stats;
        stats.values[kLevel] = row[3];
        stats.values[kSkillPts] = row[4];
        stats.skills[3] = static_cast<std::uint8_t>(row[2]);
        stats.skills[1] = static_cast<std::uint8_t>(row[8]);
        const bool learned = d2d::rules::learn_skill(tables, 1, 3, stats.skills, stats, { row[5], 30, 30, 30 });
        assert(learned == (row[10] != 0));
        assert(stats.values[kSkillPts] == row[4] - row[10]);
    }
}

// Each row's gold leaving the purse.
void drop_gold() {
    using namespace d2d::d2s;
    d2d::test::TestData test;
    World world(&test.data, -1, -1);
    auto& values = world.actor->character.stats.values;
    constexpr std::uint32_t now = 1000;
    for (const auto& row : kGoldRows) {
        values[kGold] = row[1];
        values[kLevel] = row[2];
        world.apply(cmd::DropGold{ row[0] }, now);
        assert(values[kGold] == row[1] - row[3]);
    }
}

}  // namespace

// The three rule tables in turn.
int main() try {
    stat_points();
    skill_points();
    drop_gold();
    std::printf("OK: %zu stat point, %zu skill point and %zu gold rows as game.exe\n",
                std::size(kStatRows), std::size(kSkillRows), std::size(kGoldRows));
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
