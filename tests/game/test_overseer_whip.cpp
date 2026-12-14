// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// OverseerWhip (srvdofunc 131, FUN_005d1f70 -> FUN_005d1e10) against Game.exe 1.14d:
// - Living BaseId 0x1c5 minions roll rand(100) before the Bloodlust check.
// - On morph (roll >= calc1 && !lusted), walks NextInClass (FUN_0054da60) by whipped
//   MonStats TransLvl (+0x4b, FUN_006510c0), calls ai_toggle(..., 15) and applies
//   sumumod (1..0x2a, suicideminion 33), never falling back to Bloodlust on missing/end row.
// Zero-MPQ regression test using d2d::test::TestData and tools/emu/overseer_whip.py cases.

#include <ai.hpp>
#include <ai/units.hpp>
#include <case_input.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <montypes.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <sstream>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

constexpr const char* kOracleCases[] = {
#include "../overseer_whip_cases.inc"
};

struct WhipCase {
    int has_target = 0;
    int alive = 0;
    int target_cls = 0;
    int summon_base = 0;
    int chance = 0;
    int lusted = 0;
    int sumumod = 0;
    std::uint32_t seed_low = 0;
    std::uint32_t seed_high = 0;
    int want_ret = 0;
    int want_act = 0;
    int want_cls = -1;
    int want_tog = -1;
    int want_umod = 0;
    std::uint32_t want_sl = 0;
    std::uint32_t want_sh = 0;
};

constexpr int kCasterRow = 0;
constexpr int kOtherRow = 9;
constexpr int kSuicideBase = 10;
constexpr int kShortSuicideBase = 20;
constexpr int kRowLimit = 24;
constexpr int kWhipSkill = 131;
constexpr int kMapTiles = 16;

float sub_centre(int sub) { return (float(sub) + 0.5f) / 5.f; }

WhipCase parse_case(const char* text) {
    WhipCase row;
    std::istringstream fields{ text };
    const bool parsed = d2d::test::read_in(fields, row.has_target, 0, 1)
                     && d2d::test::read_in(fields, row.alive, 0, 1)
                     && d2d::test::read_in(fields, row.target_cls, 1, 9)
                     && d2d::test::read_in(fields, row.summon_base, 10, 20)
                     && d2d::test::read_in(fields, row.chance, 0, 100)
                     && d2d::test::read_in(fields, row.lusted, 0, 1)
                     && d2d::test::read_in(fields, row.sumumod, 0, 100)
                     && bool(fields >> row.seed_low >> row.seed_high)
                     && d2d::test::read_in(fields, row.want_ret, 0, 1)
                     && d2d::test::read_in(fields, row.want_act, 0, 2)
                     && d2d::test::read_in(fields, row.want_cls, -1, 21)
                     && d2d::test::read_in(fields, row.want_tog, -1, 15)
                     && d2d::test::read_in(fields, row.want_umod, 0, 42)
                     && bool(fields >> row.want_sl >> row.want_sh);
    assert(parsed);
    return row;
}

Level make_level() {
    Level level;
    level.id = d2d::rules::level_ids::kBloodyFoothills;
    level.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
    level.walk.assign(std::size_t(kMapTiles * 5 * kMapTiles * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });
    return level;
}

void build_fixture(d2d::test::TestData& fixture, const WhipCase& row) {
    auto& data = fixture.data;
    data.mon_bin.assign(0x1c6, std::size_t(kOtherRow));
    for (int idx = 0; idx < kRowLimit; ++idx) data.mon_bin[std::size_t(idx)] = std::size_t(idx);
    // Real monstats.bin strips the Expansion separator, so mon_bin[0x1c5] points to
    // minion1 at a distinct row index (unlike raw 0x1c5 in Game.exe).
    data.mon_bin[0x1c5] = 1;
    data.monsters.types.resize(kRowLimit);
    data.mon_npc.resize(kRowLimit);
    fixture.mon_level(1, 100, 10, 10, 10);
    data.states["bloodlust"].curse = true;

    auto& whip = fixture.skill(kWhipSkill, "OverseerWhip");
    whip.srvdofunc = d2d::rules::ServerDoFunction::kOverseerWhip;
    whip.auratarget = "bloodlust";
    whip.summon = row.summon_base == kSuicideBase ? "suicideminion1" : "shortsuicide1";
    whip.summode = "NU";
    whip.sumumod = row.sumumod;
    whip.calc[0].code = { { d2d::rules::Calc::Const, row.chance } };
    whip.auralen.code = { { d2d::rules::Calc::Const, 100 } };

    auto& caster = fixture.monster(kCasterRow, "overseer1");
    caster.ai_name = "Fallen";
    caster.size = 2;
    caster.can_walk = true;
    caster.velocity = 4;
    data.mon_npc[kCasterRow].shape = UnitShape::monster(2, false, false, false);

    for (int idx = 1; idx <= 8; ++idx) {
        auto& minion = fixture.monster(idx, "minion" + std::to_string(idx));
        minion.base = 1;
        minion.trans_lvl = idx - 1;
        minion.ai_name = "Minion";
        minion.size = 2;
        minion.can_walk = true;
        data.mon_npc[std::size_t(idx)].shape = UnitShape::monster(2, false, false, false);
    }

    auto& other = fixture.monster(kOtherRow, "other");
    other.base = 0x10;
    other.trans_lvl = 2;
    other.ai_name = "Fallen";
    other.size = 2;
    other.can_walk = true;
    data.mon_npc[kOtherRow].shape = UnitShape::monster(2, false, false, false);

    for (int step = 0; step < 8; ++step) {
        const int idx = kSuicideBase + step;
        auto& suicide = fixture.monster(idx, "suicideminion" + std::to_string(step + 1));
        suicide.base = kSuicideBase;
        suicide.next_in_class = step < 7 ? idx + 1 : -1;
        suicide.ai_name = "SuicideMinion";
        suicide.size = 2;
        suicide.can_walk = true;
        data.mon_npc[std::size_t(idx)].shape = UnitShape::monster(2, false, false, false);
    }

    for (int step = 0; step < 2; ++step) {
        const int idx = kShortSuicideBase + step;
        auto& short_suicide = fixture.monster(idx, "shortsuicide" + std::to_string(step + 1));
        short_suicide.base = kShortSuicideBase;
        short_suicide.next_in_class = step == 0 ? idx + 1 : -1;
        short_suicide.ai_name = "SuicideMinion";
        short_suicide.size = 2;
        short_suicide.can_walk = true;
        data.mon_npc[std::size_t(idx)].shape = UnitShape::monster(2, false, false, false);
    }
}

void check_special15_think(bool untraced_ai) {
    WhipCase row;
    row.has_target = 1;
    row.alive = 1;
    row.target_cls = 4;
    row.summon_base = kShortSuicideBase;
    row.chance = 0;
    row.lusted = 0;
    row.sumumod = 33;

    d2d::test::TestData fixture;
    build_fixture(fixture, row);
    // Exercise empty summode fallback ("NU" string_view literal) alongside exhausted NextInClass.
    fixture.skill(kWhipSkill, "OverseerWhip").summode.clear();
    auto& minion4 = fixture.data.monsters.types[std::size_t(row.target_cls)];
    if (untraced_ai) minion4.ai_name = "UntracedTestAI";
    minion4.melee_rng = 3;
    minion4.diff[0].aidel = 15;
    minion4.diff[0].aip = { 50, 15, 100, 15, 10, 0, 0, 0 };

    const auto& data = fixture.data;
    const Level level = make_level();
    const Crowd crowd;
    std::vector<Missile> shots;
    d2d::rules::Rng loop_rng(7);
    d2d::rules::Rng spawn(0x5eed);

    std::vector<Monster> pack;
    pack.push_back(make_monster(data, kCasterRow, sub_centre(20), sub_centre(20), spawn, 0));
    pack[0].id = 1;
    pack[0].skill = kWhipSkill;
    pack[0].skill_unit = 1;
    pack[0].mode = "SC";
    pack[0].struck = false;
    pack[0].scheduled_action_ms = 80;

    pack.push_back(make_monster(data, row.target_cls, sub_centre(24), sub_centre(20), spawn, 0));
    pack[1].id = 2;

    std::array<Foe, 1> foes{};
    foes[0].x = sub_centre(25);
    foes[0].y = sub_centre(20);
    foes[0].size = 2;
    foes[0].alive = true;

    monster_update(data, level, pack[0], foes, loop_rng, 80, 0.04f, crowd, shots, pack);
    assert(pack[1].type == row.target_cls);
    assert(pack[1].special == 15);
    assert(pack[1].mode == "NU");
    assert(pack[1].aware);
    assert(pack[1].ai_state == 0);
    assert(pack[1].curse.skill == -1);

    pack[1].next_act = 200;
    monster_update(data, level, pack[1], foes, loop_rng, 200, 0.04f, crowd, shots, pack);
    assert(pack[1].ai_state == 15);   // SuicideMinion: aip[4] (10) + frame (200 / 40 = 5)
    assert(pack[1].mode == "NU");
    assert(pack[1].alive());

    pack[1].next_act = 680;
    monster_update(data, level, pack[1], foes, loop_rng, 680, 0.04f, crowd, shots, pack);
    assert(pack[1].hit_points == 0);
    assert(pack[1].mode == "DT");
}

}   // namespace

int main() try {
    std::ptrdiff_t checked = 0;
    for (const char* text : kOracleCases) {
        const WhipCase row = parse_case(text);
        d2d::test::TestData fixture;
        build_fixture(fixture, row);
        const auto& data = fixture.data;
        const Level level = make_level();
        const Crowd crowd;
        std::vector<Missile> shots;
        d2d::rules::Rng loop_rng(7);
        d2d::rules::Rng spawn(0x5eed);

        std::vector<Monster> pack;
        pack.push_back(make_monster(data, kCasterRow, sub_centre(20), sub_centre(20), spawn, 0));
        pack[0].id = 1;
        pack[0].seed.low = row.seed_low;
        pack[0].seed.high = row.seed_high;
        pack[0].skill = kWhipSkill;
        pack[0].skill_unit = row.has_target ? 1 : -1;
        pack[0].mode = "SC";
        pack[0].struck = false;
        pack[0].scheduled_action_ms = 80;

        if (row.has_target) {
            pack.push_back(make_monster(data, row.target_cls, sub_centre(24), sub_centre(20), spawn, 0));
            pack[1].id = 2;
            if (!row.alive) {
                pack[1].hit_points = 0;
                pack[1].mode = "DD";
            }
            if (row.lusted) pack[1].curse = { kWhipSkill, 1, 5000 };
        }

        std::array<Foe, 1> foes{};
        foes[0].x = sub_centre(20);
        foes[0].y = sub_centre(10);
        foes[0].size = 2;
        foes[0].alive = true;

        monster_update(data, level, pack[0], foes, loop_rng, 80, 0.04f, crowd, shots, pack);

        const std::uint32_t got_sl = pack[0].seed.low;
        const std::uint32_t got_sh = pack[0].seed.high;
        assert(got_sl == row.want_sl && got_sh == row.want_sh);

        if (row.has_target) {
            const auto& whipped = pack[1];
            if (row.want_act == 2) {
                const bool expect_cls = row.want_cls >= 0 ? whipped.type == row.want_cls : whipped.type == row.target_cls;
                const bool toggled = whipped.special == row.want_tog;
                const bool has_umod = row.want_umod > 0
                    ? std::ranges::contains(whipped.mods, row.want_umod)
                    : (!std::ranges::contains(whipped.mods, 33) && !std::ranges::contains(whipped.mods, 43));
                const bool no_bloodlust = whipped.curse.skill == -1;
                const bool mode_ok = whipped.aware && whipped.mode == "NU";
                assert(expect_cls && toggled && has_umod && no_bloodlust && mode_ok);
            } else if (row.want_act == 1) {
                const bool kept_cls = whipped.type == row.target_cls;
                const bool bloodlusted = whipped.curse.skill == kWhipSkill && whipped.curse.until == 80 + 100 * 40;
                assert(kept_cls && bloodlusted);
            } else {
                const bool untouched = whipped.type == row.target_cls && (!row.lusted ? whipped.curse.skill == -1 : whipped.curse.skill == kWhipSkill);
                assert(untouched);
            }
        }
        ++checked;
    }

    check_special15_think(false);
    check_special15_think(true);

    std::printf("test_overseer_whip: %td oracle assertions + special == 15 think assertions passed\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_overseer_whip: %s\n", error.what());
    return 1;
}
