// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Zero-MPQ differential test for passive stat gating and active caster aura
// passivestats (FUN_00646d60 / FUN_005cf010 / FUN_005cf3a0 / FUN_005d0920):
// replays frozen game.exe 1.14d oracle cases from
// tests/passive_stats_gate_cases.inc against Fight::update_fighters.

#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <iterator>
#include <string>

using namespace d2d::game;

namespace {

#include "../passive_stats_gate_cases.inc"

constexpr int kModePassiveOff = 0;
constexpr int kModeFriendlyCaster = 2;
constexpr int kModeEnemyCaster = 3;
constexpr int kModeHolyFreezeCaster = 4;

std::string state_name(int state) {
    switch (state) {
        case 29: return "passive_blessedaim";
        case 35: return "resistfire";
        case 40: return "blessedaim";
        case 49: return "fanaticism";
        case 80: return "swordmastery";
        case 101: return "holyfire";
        case 105: return "holywind";
        case 108: return "holyshock";
        case 110: return "passive_resistfire";
        case 153: return "cloak_of_shadows";
        default: return state > 0 ? "state_" + std::to_string(state) : std::string{};
    }
}

void run_case(const PassiveGateCase& row) {
    d2d::test::TestData test;
    auto& skill = test.skill(row.skill_id, row.name);
    skill.aura = (row.mode == kModeFriendlyCaster || row.mode == kModeEnemyCaster || row.mode == kModeHolyFreezeCaster);
    if (row.mode == kModeFriendlyCaster) skill.srvdofunc = d2d::rules::ServerDoFunction::kFriendlyAura;
    else if (row.mode == kModeEnemyCaster) skill.srvdofunc = d2d::rules::ServerDoFunction::kEnemyAura;
    else if (row.mode == kModeHolyFreezeCaster) skill.srvdofunc = d2d::rules::ServerDoFunction::kHolyFreeze;
    else if (row.skill_id == 264) skill.srvdofunc = d2d::rules::ServerDoFunction::kCloakOfShadows;
    skill.aurastate = state_name(row.aurastate);
    skill.auratarget = skill.aurastate;
    skill.passive_state = state_name(row.passivestate);
    skill.aurarange.code = { { d2d::rules::Calc::Const, 20 } };
    skill.aurastat.fill(-1);
    if (row.astat1 >= 0) {
        skill.aurastat[0] = row.astat1;
        skill.aura_calc[0].code = { { d2d::rules::Calc::Const, row.aval1 } };
    }
    if (row.astat2 >= 0) {
        skill.aurastat[1] = row.astat2;
        skill.aura_calc[1].code = { { d2d::rules::Calc::Const, row.aval2 } };
    }
    skill.passive_stat.fill(-1);
    if (row.pstat1 >= 0) {
        skill.passive_stat[0] = row.pstat1;
        skill.passive_calc[0].code = { { d2d::rules::Calc::Const, row.pval1 } };
    }
    if (row.pstat2 >= 0) {
        skill.passive_stat[1] = row.pstat2;
        skill.passive_calc[1].code = { { d2d::rules::Calc::Const, row.pval2 } };
    }
    if (row.pstat3 >= 0) {
        skill.passive_stat[2] = row.pstat3;
        skill.passive_calc[2].code = { { d2d::rules::Calc::Const, row.pval3 } };
    }

    Level level;
    level.id = d2d::rules::level_ids::kBloodMoor;
    level.ds1 = d2d::ds1::Map(24, 24, 1, 1);
    level.walk.assign(std::size_t(24 * 5 * 24 * 5), 0);

    World world(&test.data, -1, -1);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    world.level = &level;
    fight.enter(&level);
    actor.character.stats.values[d2d::d2s::kLevel] = 30;
    actor.character.stats.values[d2d::d2s::kLife] = 1000 << 8;
    actor.character.stats.values[d2d::d2s::kMaxLife] = 1000 << 8;
    actor.character.stats.values[d2d::d2s::kMana] = 1000 << 8;
    actor.character.stats.values[d2d::d2s::kMaxMana] = 1000 << 8;
    actor.player.x = 12.5f;
    actor.player.y = 12.5f;
    fight.skill_base = [&](int id) { return id == row.skill_id ? 6 : 0; };
    fight.skill_level = [&](int id) { return id == row.skill_id ? 6 : 0; };
    actor.aura = (row.mode == kModePassiveOff) ? 0 : row.skill_id;

    fight.update_fighters(1000);

    constexpr std::array<int, 15> kTrackedStats{
        16, 25, 40, 48, 49, 50, 51, 54, 55, 68, 69, 119, 342, 343, 344,
    };
    for (const int stat : kTrackedStats) {
        int want = 0;
        for (int k = 0; k < row.want_count; ++k) {
            if (row.want_stat[k] == stat) want = row.want_val[k];
        }
        const int got = int(actor.psum[std::size_t(stat)]);
        if (got != want) {
            std::fprintf(stderr, "FAIL %s stat %d: got=%d want=%d\n", row.name, stat, got, want);
            assert(got == want);
        }
    }
    if (row.skill_id == 100) {
        const int want_cap = (row.mode == kModePassiveOff) ? 80 : 85;
        assert(actor.player_combat.res_max[0] == want_cap);
    }
}

}  // namespace

int main() {
    try {
        for (const auto& row : kPassiveGateCases) run_case(row);
        std::printf("test_passive_stats_gate: %zu/%zu cases ok\n", std::size(kPassiveGateCases), std::size(kPassiveGateCases));
    } catch (const std::exception& err) {
        std::fprintf(stderr, "test_passive_stats_gate: %s\n", err.what());
        return 1;
    }
    return 0;
}
