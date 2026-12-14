// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// ImpTeleport (srvdofunc 129, FUN_005d1ab0 -> FUN_005d18e0 / FUN_005d19d0 / FUN_005ccc80):
// - Requires a valid aurastate (+0x80) entry on the skill row.
// - Resolves imp1 (0x1ec), barricadetower (0x1b3), and siegebeast1 (0x1b9) via
//   game_data.mon_bin so Expansion-shifted rows match Game.exe.
// - Bound (dismount): teleports with free_spot_near(0x1c09), ignoring failure,
//   then unbinds both units and kills (< 10% whole HP) or clears special to 0.
// - Target unit (mount): requires unbound alive (!DT/DD) mount, moves onto its
//   spot, and binds/toggles special 16 + imp_ride_pick when BaseIds match.
// - Unbound, no target: uses free_spot_near(0x1c09), staying put if blocked.
// Zero-MPQ regression test using d2d::test::TestData and tools/emu/imp_teleport.py cases.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct ImpCase {
    int skill_valid;
    int state_id;
    int riding;
    int caster_cls;
    int has_target;
    int target_dead;
    int target_bound;
    int target_cls;
    int bound_cls;
    int cur_hp_pts;
    int cur_hp_frac;
    int max_hp_pts;
    int tp0_ok;
    int tp1_ok;
    int flag1_ok;
    int want_ret;
    int want_8f;
    int want_caster_bound;
    int want_other_bound;
    int want_killed;
    int want_special;
    int want_teleported;
    int want_flags_0e;
    int want_event_cleared;
};

constexpr ImpCase kOracleCases[] = {
#include "../imp_teleport_cases.inc"
};

constexpr int kRowLimit = 520;
constexpr int kSkillImpTp = 129;
constexpr int kSkillOther = 130;
constexpr int kMapTiles = 16;
constexpr int kMapSubtiles = kMapTiles * 5;
constexpr int kCasterX = 20;
constexpr int kCasterY = 20;
constexpr int kSkillX = 50;
constexpr int kSkillY = 50;
constexpr int kMountX = 35;
constexpr int kMountY = 35;

float sub_centre(int sub) { return (float(sub) + 0.5f) / 5.f; }
int d2d_row(int raw_cls) { return raw_cls + 1; }

Level make_level() {
    Level level;
    level.id = d2d::rules::level_ids::kBloodyFoothills;
    level.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
    level.walk.assign(std::size_t(kMapSubtiles) * std::size_t(kMapSubtiles), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });
    return level;
}

void block_all(Level& level, std::uint16_t bits) { level.walk.assign(level.walk.size(), bits); }

void build_fixture(d2d::test::TestData& fixture, const ImpCase& row) {
    auto& data = fixture.data;
    // Shift binary rows by +1 like real LoD data (after the stripped Expansion row)
    // so hardcoded raw 0x1b3 / 0x1b9 / 0x1ec checks without mon_bin would fail.
    data.mon_bin.assign(0x1ED, 0);
    for (int idx = 0; idx < 0x1ED; ++idx) data.mon_bin[std::size_t(idx)] = std::size_t(d2d_row(idx));
    data.monsters.types.resize(kRowLimit);
    data.mon_npc.resize(kRowLimit);
    fixture.mon_level(1, 100, 10, 10, 10);
    fixture.state("attached");

    auto& imp_tp = fixture.skill(kSkillImpTp, "Imp Teleport");
    imp_tp.srvdofunc = d2d::rules::ServerDoFunction::kImpTeleport;
    if (row.state_id == 0x8F) imp_tp.aurastate = "attached";
    else if (row.state_id >= 0) imp_tp.aurastate = "unloaded_state";

    auto& nop_skill = fixture.skill(kSkillOther, "Dummy");
    nop_skill.srvdofunc = d2d::rules::ServerDoFunction::kSiegeBeastStomp;

    auto define_type = [&](int raw_cls, const std::string& id, int raw_base, std::string ai_name, bool with_skills) {
        const int row_id = d2d_row(raw_cls);
        auto& type = fixture.monster(row_id, id, d2d_row(raw_base));
        type.ai_name = std::move(ai_name);
        type.size = 2;
        type.killable = true;
        type.can_walk = true;
        type.velocity = 4;
        if (with_skills) {
            type.skill[2] = "ImpFireball";
            type.skill[4] = "ImpInferno";
        }
        data.mon_npc[std::size_t(row_id)].shape = UnitShape::monster(2, false, false, false);
    };

    define_type(0x1EC, "imp1", 0x1EC, "Imp", true);
    define_type(505, "imp2", 0x1EC, "Imp", true);
    define_type(0x1B3, "barricadetower", 0x1B3, "SiegeTower", false);
    define_type(506, "barricadetower_var", 0x1B3, "SiegeTower", false);
    define_type(0x1B9, "siegebeast1", 0x1B9, "SiegeBeast", false);
    define_type(507, "siegebeast_var", 0x1B9, "SiegeBeast", false);
    define_type(508, "other_mon", 0x10, "Fallen", false);
    define_type(0x10, "base_other", 0x10, "Fallen", false);
}

void run_oracle_case(const ImpCase& row) {
    d2d::test::TestData fixture;
    build_fixture(fixture, row);
    const auto& data = fixture.data;
    Level level = make_level();
    const Crowd crowd;
    std::vector<Missile> shots;
    d2d::rules::Rng loop_rng(7);
    d2d::rules::Rng spawn(0x5eed);

    if (row.riding && !row.tp0_ok) block_all(level, 0x0400);
    if (!row.riding && !row.has_target && !row.tp1_ok) block_all(level, 0x0400);

    std::vector<Monster> pack;
    pack.push_back(make_monster(data, d2d_row(row.caster_cls), sub_centre(kCasterX), sub_centre(kCasterY), spawn, 0));
    pack[0].id = 101;
    pack[0].seed = d2d::rules::Rng(0x12345);
    pack[0].stats.hit_points = row.max_hp_pts;
    pack[0].max_life_frac = 0;
    if (row.cur_hp_pts == 0 && row.max_hp_pts <= 0) pack[0].stats.hit_points = 100;
    const int cur_fine = (row.cur_hp_pts << 8) | row.cur_hp_frac;
    // Keep caster alive (hit_points >= 1) while preserving exact floored whole HP (cur_fine >> 8 == 0 when cur_hp_pts == 0).
    pack[0].set_life_fine(cur_fine > 0 ? cur_fine : 1);
    pack[0].skill = row.skill_valid ? kSkillImpTp : kSkillOther;
    pack[0].skill_x = kSkillX;
    pack[0].skill_y = kSkillY;
    pack[0].mode = "SC";
    pack[0].struck = false;
    pack[0].scheduled_action_ms = 80;

    // pack[1] = target mount if has_target, or existing bound unit if riding
    const int partner_cls = row.has_target ? row.target_cls : row.bound_cls;
    const float partner_x = row.riding ? sub_centre(kCasterX) : (row.has_target && !row.flag1_ok) ? -2.f : sub_centre(kMountX);
    const float partner_y = row.riding ? sub_centre(kCasterY) : (row.has_target && !row.flag1_ok) ? -2.f : sub_centre(kMountY);
    pack.push_back(make_monster(data, d2d_row(partner_cls), partner_x, partner_y, spawn, 0));
    pack[1].id = 202;

    if (row.riding) {
        pack[0].riding = true;
        pack[0].bound = 1;
        pack[0].special = 1;
        pack[1].bound = 0;
    } else {
        pack[0].special = -1;
    }

    if (row.has_target) {
        pack[0].skill_unit = 1;
        if (row.target_dead == 1) {
            pack[1].mode = "DT";   // positive HP isolates mount->mode != "DT"
        } else if (row.target_dead == 2) {
            pack[1].mode = "DD";   // positive HP isolates mount->mode != "DD"
        } else if (row.target_dead == 3) {
            pack[1].hit_points = 0;   // NU mode isolates mount->alive()
        }
        if (row.target_bound) {
            pack.push_back(make_monster(data, d2d_row(0x1EC), sub_centre(kMountX + 2), sub_centre(kMountY), spawn, 0));
            pack[2].id = 303;
            pack[1].bound = 2;
            pack[2].bound = 1;
        }
    } else {
        pack[0].skill_unit = -1;
    }

    const d2d::rules::Rng expected_pick_rng = pack[0].seed;
    std::array<Foe, 1> foes{};
    foes[0].x = sub_centre(10);
    foes[0].y = sub_centre(10);
    foes[0].size = 2;
    foes[0].alive = true;

    monster_update(data, level, pack[0], foes, loop_rng, 80, 0.04f, crowd, shots, pack);

    const bool expected_riding = row.want_8f != 0;
    assert(pack[0].riding == expected_riding);

    if (row.want_teleported == 0) {
        assert(pack[0].unit.x.subtile() == kCasterX && pack[0].unit.y.subtile() == kCasterY);
    } else if (row.want_teleported == 1) {
        assert(pack[0].unit.x.subtile() == kSkillX && pack[0].unit.y.subtile() == kSkillY);
    } else if (row.want_teleported == 2) {
        assert(pack[0].unit.x.subtile() == kMountX && pack[0].unit.y.subtile() == kMountY);
    }

    assert(pack[0].bound == (row.want_caster_bound ? 1 : -1));
    assert(pack[1].bound == (row.want_other_bound ? (row.want_caster_bound ? 0 : 2) : -1));

    assert(pack[0].alive() == (row.want_killed == 0));
    if (row.want_killed) {
        assert(pack[0].mode == "DT");
        assert(pack[0].life_frac == 0);
    } else {
        assert(pack[0].targetable() == (row.want_flags_0e != 0));
    }

    if (row.want_special >= 0) assert(pack[0].special == row.want_special);
    if (!row.riding && row.want_8f) {
        d2d::rules::Rng ref_rng = expected_pick_rng;
        const int expected_pick = d2d::rules::imp_ride_pick(ref_rng, true, true);
        assert(pack[0].ai_state2 == expected_pick);
    }
}

void test_0x1c09_masks_and_zero_max_hp() {
    ImpCase base = kOracleCases[8];   // valid Imp on SiegeBeast_var
    d2d::test::TestData fixture;
    build_fixture(fixture, base);
    const auto& data = fixture.data;
    d2d::rules::Rng spawn(0x5eed);
    d2d::rules::Rng loop_rng(9);
    std::vector<Missile> shots;
    std::array<Foe, 1> foes{};
    foes[0].x = sub_centre(10);
    foes[0].y = sub_centre(10);
    foes[0].size = 2;
    foes[0].alive = true;

    // 1. No-mount fallback (FUN_005ccc80): Crowd monster blocker on (kSkillX, kSkillY) pushes
    // destination to adjacent free subtile, and full 0x1c09 block leaves caster in place (no nearest_free jump).
    {
        Level level = make_level();
        Crowd crowd;
        UnitState blocker{ .x = Fine::centre(kSkillX), .y = Fine::centre(kSkillY),
                           .shape = UnitShape::monster(2, false, false, false) };
        crowd.units.push_back(&blocker);
        std::vector<Monster> pack{ make_monster(data, d2d_row(0x1EC), sub_centre(kCasterX), sub_centre(kCasterY), spawn, 0) };
        pack[0].id = 1; pack[0].skill = kSkillImpTp; pack[0].skill_unit = -1;
        pack[0].skill_x = kSkillX; pack[0].skill_y = kSkillY;
        pack[0].mode = "SC"; pack[0].struck = false; pack[0].scheduled_action_ms = 80;
        monster_update(data, level, pack[0], foes, loop_rng, 80, 0.04f, crowd, shots, pack);
        assert(!(pack[0].unit.x.subtile() == kSkillX && pack[0].unit.y.subtile() == kSkillY));
        assert(std::abs(pack[0].unit.x.subtile() - kSkillX) <= 3 && std::abs(pack[0].unit.y.subtile() - kSkillY) <= 3);

        block_all(level, 0x0800);
        pack[0].unit.x = Fine::centre(kCasterX); pack[0].unit.y = Fine::centre(kCasterY);
        pack[0].skill = kSkillImpTp; pack[0].mode = "SC"; pack[0].struck = false; pack[0].scheduled_action_ms = 160;
        monster_update(data, level, pack[0], foes, loop_rng, 160, 0.04f, crowd, shots, pack);
        assert(pack[0].unit.x.subtile() == kCasterX && pack[0].unit.y.subtile() == kCasterY);
    }

    // 2. Dismount with stats.hit_points == 0 (FUN_00621f20 returns 0 -> < 10% -> dies),
    // and check 0x1c09 unit bits: merc (0x2000) does NOT block 0x1c09, whereas
    // a regular monster (0x1000) DOES push the landing spot off (kSkillX, kSkillY).
    {
        Level level = make_level();
        block_all(level, 0x0400);
        Crowd crowd;
        std::vector<Monster> pack{
            make_monster(data, d2d_row(505), sub_centre(kCasterX), sub_centre(kCasterY), spawn, 0),
            make_monster(data, d2d_row(506), sub_centre(kCasterX), sub_centre(kCasterY), spawn, 0),
        };
        pack[0].id = 1; pack[1].id = 2;
        pack[0].riding = true; pack[0].bound = 1; pack[1].bound = 0; pack[0].special = 16;
        pack[0].hit_points = 50; pack[0].life_frac = 128; pack[0].stats.hit_points = 0;
        pack[0].skill = kSkillImpTp; pack[0].skill_unit = -1;
        pack[0].skill_x = kSkillX; pack[0].skill_y = kSkillY;
        pack[0].mode = "SC"; pack[0].struck = false; pack[0].scheduled_action_ms = 80;
        monster_update(data, level, pack[0], foes, loop_rng, 80, 0.04f, crowd, shots, pack);
        assert(pack[0].unit.x.subtile() == kCasterX && pack[0].unit.y.subtile() == kCasterY);
        assert(!pack[0].alive() && pack[0].mode == "DT" && pack[0].life_frac == 0);
        assert(pack[0].bound == -1 && pack[1].bound == -1 && !pack[0].riding);

        Level merc_level = make_level();
        Crowd merc_crowd;
        UnitState merc{ .x = Fine::centre(kSkillX), .y = Fine::centre(kSkillY),
                        .shape = UnitShape::monster(2, true, false, false) };
        merc_crowd.units.push_back(&merc);
        std::vector<Monster> pack2{
            make_monster(data, d2d_row(0x1EC), sub_centre(kCasterX), sub_centre(kCasterY), spawn, 0),
            make_monster(data, d2d_row(0x1B9), sub_centre(kCasterX), sub_centre(kCasterY), spawn, 0),
        };
        pack2[0].id = 1; pack2[1].id = 2;
        pack2[0].riding = true; pack2[0].bound = 1; pack2[1].bound = 0; pack2[0].special = 16;
        pack2[0].stats.hit_points = 100; pack2[0].max_life_frac = 0; pack2[0].set_life_fine(10 << 8);
        pack2[0].skill = kSkillImpTp; pack2[0].skill_unit = -1;
        pack2[0].skill_x = kSkillX; pack2[0].skill_y = kSkillY;
        pack2[0].mode = "SC"; pack2[0].struck = false; pack2[0].scheduled_action_ms = 80;
        monster_update(data, merc_level, pack2[0], foes, loop_rng, 80, 0.04f, merc_crowd, shots, pack2);
        assert(pack2[0].alive() && pack2[0].special == 0 && pack2[0].bound == -1 && pack2[1].bound == -1);
        assert(pack2[0].unit.x.subtile() == kSkillX && pack2[0].unit.y.subtile() == kSkillY);

        Crowd mon_crowd;
        UnitState mon{ .x = Fine::centre(kSkillX), .y = Fine::centre(kSkillY),
                       .shape = UnitShape::monster(2, false, false, false) };
        mon_crowd.units.push_back(&mon);
        std::vector<Monster> pack3{
            make_monster(data, d2d_row(0x1EC), sub_centre(kCasterX), sub_centre(kCasterY), spawn, 0),
            make_monster(data, d2d_row(0x1B9), sub_centre(kCasterX), sub_centre(kCasterY), spawn, 0),
        };
        pack3[0].id = 1; pack3[1].id = 2;
        pack3[0].riding = true; pack3[0].bound = 1; pack3[1].bound = 0; pack3[0].special = 16;
        pack3[0].stats.hit_points = 100; pack3[0].max_life_frac = 0; pack3[0].set_life_fine(10 << 8);
        pack3[0].skill = kSkillImpTp; pack3[0].skill_unit = -1;
        pack3[0].skill_x = kSkillX; pack3[0].skill_y = kSkillY;
        pack3[0].mode = "SC"; pack3[0].struck = false; pack3[0].scheduled_action_ms = 80;
        monster_update(data, merc_level, pack3[0], foes, loop_rng, 80, 0.04f, mon_crowd, shots, pack3);
        assert(pack3[0].alive() && pack3[0].special == 0 && pack3[0].bound == -1 && pack3[1].bound == -1);
        assert(!(pack3[0].unit.x.subtile() == kSkillX && pack3[0].unit.y.subtile() == kSkillY));
    }

    // 3. Whole-HP truncation (life_fine() >> 8): 9.5/100 (hit_points=10, life_frac=128) dies,
    // while 10.5/100 (hit_points=11, life_frac=128) survives.
    {
        Level level = make_level();
        Crowd crowd;
        for (const bool should_die : { true, false }) {
            std::vector<Monster> pack{
                make_monster(data, d2d_row(0x1EC), sub_centre(kCasterX), sub_centre(kCasterY), spawn, 0),
                make_monster(data, d2d_row(0x1B9), sub_centre(kCasterX), sub_centre(kCasterY), spawn, 0),
            };
            pack[0].id = 1; pack[1].id = 2;
            pack[0].riding = true; pack[0].bound = 1; pack[1].bound = 0; pack[0].special = 16;
            pack[0].stats.hit_points = 100; pack[0].max_life_frac = 0;
            pack[0].set_life_fine(((should_die ? 9 : 10) << 8) | 128);
            assert(pack[0].hit_points == (should_die ? 10 : 11) && pack[0].life_frac == 128);
            pack[0].skill = kSkillImpTp; pack[0].skill_unit = -1;
            pack[0].skill_x = kSkillX; pack[0].skill_y = kSkillY;
            pack[0].mode = "SC"; pack[0].struck = false; pack[0].scheduled_action_ms = 80;
            monster_update(data, level, pack[0], foes, loop_rng, 80, 0.04f, crowd, shots, pack);
            assert(!pack[0].riding && pack[0].bound == -1 && pack[1].bound == -1);
            if (should_die) assert(!pack[0].alive() && pack[0].mode == "DT" && pack[0].life_frac == 0);
            else assert(pack[0].alive() && pack[0].special == 0);
        }
    }

    // 4. Orphaned riding imp across a level seam (riding=true, bound=-1) still dismounts
    // and checks < 10% whole HP rather than staying untargetable.
    {
        Level level = make_level();
        Crowd crowd;
        for (const int fine_hp : { 50 << 8, (9 << 8) | 128 }) {
            std::vector<Monster> pack{
                make_monster(data, d2d_row(0x1EC), sub_centre(kCasterX), sub_centre(kCasterY), spawn, 0),
            };
            pack[0].id = 1;
            pack[0].riding = true; pack[0].bound = -1; pack[0].special = 16;
            pack[0].stats.hit_points = 100; pack[0].max_life_frac = 0;
            pack[0].set_life_fine(fine_hp);
            pack[0].skill = kSkillImpTp; pack[0].skill_unit = -1;
            pack[0].skill_x = kSkillX; pack[0].skill_y = kSkillY;
            pack[0].mode = "SC"; pack[0].struck = false; pack[0].scheduled_action_ms = 80;
            monster_update(data, level, pack[0], foes, loop_rng, 80, 0.04f, crowd, shots, pack);
            assert(!pack[0].riding && pack[0].bound == -1);
            if (fine_hp >> 8 < 10) assert(!pack[0].alive() && pack[0].mode == "DT");
            else assert(pack[0].alive() && pack[0].targetable() && pack[0].special == 0);
        }
    }
}

}   // namespace

int main() try {
    std::ptrdiff_t checked = 0;
    for (const auto& row : kOracleCases) {
        run_oracle_case(row);
        ++checked;
    }
    test_0x1c09_masks_and_zero_max_hp();
    std::printf("test_imp_teleport: %td oracle cases + 0x1c09/zero-max-hp checks passed\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_imp_teleport: %s\n", error.what());
    return 1;
}
