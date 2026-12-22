// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d summons.cpp fidelity regression test:
// - Fight::corpse_takes bounds-checks corpse.type (FUN_00645510 / FUN_004638a0)
// - Fight::corpse_near uses Monster::usable_corpse() (!gone && mode == "DD" && !corpse_used && !shatter)
// - Fight::summon_one bounds-checks type against monsters.types and mon_npc,
//   and resolves 0x16b/0x16c (FUN_005c4430) and 0x1a1/0x1a2 (FUN_006235a0) via mon_bin
//   with empty-mon_bin fallback
// - Fight::pet_breath checks pet.target_hero < 0, bounds-checks pet.target, and uses
//   mode-only liveness (!gone && mode != "DT" && mode != "DD", FUN_005541b0)
// Note: player/null/allow_dt cases and kKindTargetPos (FUN_0056d2c0 hash-table lookup)
// are verified directly by tools/emu/summons_corpse_bin.py; the replay counts them as
// skipped rather than claiming they ran in Fight.
// Zero-MPQ regression test using d2d::test::TestData.

#include <ai/units.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <mon_equip.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct SummonsOracleCase {
    int kind;
    int unit_type;
    int cls;
    int mode;
    int gone;
    int allow_dt;
    int null_unit;
    int in_hash;
    int tx;
    int ty;
    int fx;
    int fy;
    int want_ret;
    int want_x;
    int want_y;
    const char* name;
};

constexpr SummonsOracleCase kCases[] = {
#include "../summons_corpse_bin_cases.inc"
};

constexpr int kKindCorpse = 0;
constexpr int kKindAlive = 1;
constexpr int kKindRaiseLook = 2;
constexpr int kKindDualWield = 3;
constexpr int kKindTargetPos = 4;

constexpr int kModeDT = 0;
constexpr int kModeDD = 12;

constexpr int kRaiseSkillId = 70;
constexpr int kSkeletonMasterySkillId = 69;
constexpr int kShadowSkillId = 268;
constexpr int kBreathSkillId = 272;
constexpr std::uint32_t kNowMs = 10000;

std::string_view mode_name(int mode) {
    if (mode == kModeDT) return "DT";
    if (mode == kModeDD) return "DD";
    return "NU";
}

d2d::rules::Calc const_calc(int val) {
    d2d::rules::Calc calc;
    calc.code.push_back({ d2d::rules::Calc::Const, val });
    return calc;
}

d2d::rules::MonType make_mon_type(const char* name, const char* ai_name = "") {
    d2d::rules::MonType type;
    type.id = name;
    type.ai_name = ai_name;
    type.size = 2;
    type.align = 0;
    type.damage_regen = 2;
    type.corpse_sel = true;
    type.velocity = 4;
    type.parts[0] = { "lit", "med", "hvy" };
    type.choices[0] = 3;
    type.diff[0].min_hp = 40;
    type.diff[0].max_hp = 40;
    type.diff[0].a1_min = 4;
    type.diff[0].a1_max = 6;
    return type;
}

void init_data(GameData& data) {
    data.max_level = 99;
    data.monsters.types.resize(0x1B0);
    for (std::size_t i = 0; i < data.monsters.types.size(); ++i) {
        data.monsters.types[i] = make_mon_type("dummy");
    }
    data.monsters.types[10] = make_mon_type("valid_corpse");
    data.monsters.types[11] = make_mon_type("bad_ext");
    data.monsters.types[11].corpse_sel = false;
    data.monsters.types[12] = make_mon_type("no_flag32");
    data.monsters.types[12].velocity = 0;
    data.monsters.types[0x16B] = make_mon_type("necroskeleton");
    data.monsters.types[0x16C] = make_mon_type("necromage");
    data.monsters.types[0x1A1] = make_mon_type("shadowwarrior");
    data.monsters.types[0x1A2] = make_mon_type("shadowmaster");
    data.monsters.types[0x1A0] = make_mon_type("not_shadow_lo");
    data.monsters.types[0x1A3] = make_mon_type("not_shadow_hi");
    // Populate 4 choices so raised_look on skeleton/mage is observable.
    data.monsters.types[0x16C].parts[0] = { "a", "b", "c", "d" };
    data.monsters.types[0x16C].choices[0] = 4;
    data.monsters.types[0x16B].parts[0] = { "a", "b", "c", "d" };
    data.monsters.types[0x16B].choices[0] = 4;

    // Deliberately keep mon_npc shorter than monsters.types to test bounds check.
    data.mon_npc.resize(20);
    data.mon_npc[10].code = "vc";
    data.mon_npc[10].root = "monsters";

    // Two claw bases so Shadow dual-wield speed averaging can be observed.
    d2d::rules::ItemInfo claw_info;
    claw_info.kind = 2;
    claw_info.type = "h2h";
    data.rules.item_info["ktr"] = claw_info;
    data.rules.item_info["clw"] = claw_info;
    d2d::rules::ItemBase ktr_base;
    ktr_base.speed = -20;
    ktr_base.bitfield1 = 0;
    data.rules.item_base["ktr"] = ktr_base;
    d2d::rules::ItemBase clw_base;
    clw_base.speed = -10;
    clw_base.bitfield1 = 0;
    data.rules.item_base["clw"] = clw_base;

    // MonEquip rows for shadow types (right hand = ktr [-20], left hand = clw [-10]).
    data.mon_equip_first.assign(0x1B0, -1);
    auto add_shadow_gear = [&](int row_id) {
        const auto start = int(data.mon_equip.size());
        d2d::rules::MonEquipRow right_row;
        right_row.monster = row_id;
        right_row.level = 1;
        right_row.oninit = false;
        right_row.item = { "ktr", "    ", "    " };
        right_row.loc = { d2d::d2s::body_location::kRightArm, 0, 0 };
        right_row.quality = { 2, 0, 0 };
        d2d::rules::MonEquipRow left_row;
        left_row.monster = row_id;
        left_row.level = 1;
        left_row.oninit = false;
        left_row.item = { "clw", "    ", "    " };
        left_row.loc = { d2d::d2s::body_location::kLeftArm, 0, 0 };
        left_row.quality = { 2, 0, 0 };
        data.mon_equip.push_back(right_row);
        data.mon_equip.push_back(left_row);
        data.mon_equip_first[std::size_t(row_id)] = start;
    };
    add_shadow_gear(0x1A1);
    add_shadow_gear(0x1A2);
    add_shadow_gear(0x1A0);
    add_shadow_gear(0x1A3);
    add_shadow_gear(10);

    // Skills: Skeleton Mastery, Raise Skeleton (do 31), Shadow (do 117 -> MirrorImage), Inferno Sentry breath (do 95).
    data.skills.rows.resize(300);

    d2d::rules::Skill mastery;
    mastery.id = kSkeletonMasterySkillId;
    mastery.name = "Skeleton Mastery";
    data.skills.rows[kSkeletonMasterySkillId] = mastery;
    data.skills.by_name[mastery.name] = kSkeletonMasterySkillId;

    d2d::rules::Skill raise;
    raise.id = kRaiseSkillId;
    raise.name = "Raise Skeleton";
    raise.srvstfunc = d2d::rules::ServerStartFunction::kRaiseSkeleton;
    raise.srvdofunc = d2d::rules::ServerDoFunction::kRaiseSkeleton;
    raise.petmax = const_calc(3);
    raise.par[0] = 50;
    data.skills.rows[kRaiseSkillId] = raise;
    data.skills.by_name[raise.name] = kRaiseSkillId;

    d2d::rules::Skill shadow;
    shadow.id = kShadowSkillId;
    shadow.name = "Shadow Warrior";
    shadow.srvdofunc = d2d::rules::ServerDoFunction::kMirrorImage;
    shadow.petmax = const_calc(1);
    shadow.par[0] = 1;
    shadow.par[1] = 1;
    data.skills.rows[kShadowSkillId] = shadow;
    data.skills.by_name[shadow.name] = kShadowSkillId;

    d2d::rules::Skill breath;
    breath.id = kBreathSkillId;
    breath.name = "Inferno Sentry";
    breath.srvdofunc = d2d::rules::ServerDoFunction::kMonsterBreath;
    breath.srvmissilea = "sentryfire";
    breath.calc[0] = const_calc(10);
    breath.calc[2] = const_calc(3);
    data.skills.rows[kBreathSkillId] = breath;
    data.skills.by_name[breath.name] = kBreathSkillId;

    GameData::MissileInfo flame;
    flame.name = "sentryfire";
    flame.skill = "Inferno Sentry";
    flame.range = 10;
    flame.anim_len = 8;
    flame.vel = 12;
    flame.param2 = 10;
    data.missiles["sentryfire"] = flame;
}

Level make_level() {
    Level level;
    level.id = d2d::rules::level_ids::kBloodMoor;
    level.ds1 = d2d::ds1::Map(20, 20, 1, 1);
    level.walk.assign(std::size_t(20 * 5 * 20 * 5), std::uint16_t(0));
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 20, .height = 20 });
    return level;
}

Monster make_mon(int id, int type, std::string_view mode, int hit_points, bool gone, float x, float y) {
    Monster mon;
    mon.id = id;
    mon.type = type;
    mon.mode = mode;
    mon.hit_points = hit_points;
    mon.stats.hit_points = 40;
    mon.gone = gone;
    mon.unit.x = x;
    mon.unit.y = y;
    return mon;
}

Fight::Hero::Pet make_breathing_pet(float x, float y, int target_idx, int target_hero) {
    Fight::Hero::Pet pet;
    pet.monster = make_mon(500, 10, "NU", 40, false, x, y);
    pet.monster.breath = kBreathSkillId;
    pet.monster.breath_until = kNowMs + 400;
    pet.monster.breath_next = kNowMs;
    pet.monster.breath_state = true;
    pet.monster.mode_until = kNowMs + 400;
    pet.shot_level = 1;
    pet.target = target_idx;
    pet.target_hero = target_hero;
    return pet;
}

int expected_dual_wield_rate() {
    // right = -20, left = -10 => -right = 20, -left = 10
    return 20 + d2d::rules::dual_wield_rate(20, 10);
}

int expected_single_wield_rate() {
    return 20;
}

std::pair<int, int> replay_oracle_cases(Fight& fight, Fight::Hero& owner, GameData& data) {
    const auto& raise = data.skills.rows[kRaiseSkillId];
    const auto& shadow = data.skills.rows[kShadowSkillId];
    int replayed = 0;
    int skipped = 0;

    for (const auto& row : kCases) {
        fight.monsters.clear();
        fight.missiles.clear();
        owner.pets.clear();
        owner.seed = d2d::rules::Rng{ 0x12345678u };
        owner.seed.high = 0;

        if (row.kind == kKindCorpse) {
            if (row.null_unit || row.unit_type != 1 || row.allow_dt != 0) {
                ++skipped;
                continue;
            }
            Monster corpse = make_mon(1, row.cls, mode_name(row.mode), 0, row.gone != 0, 10.f, 10.f);
            fight.monsters.push_back(corpse);
            if (row.mode == kModeDD && !row.gone) {
                const bool took = fight.corpse_takes(d2d::rules::ServerStartFunction::kRaiseSkeleton, corpse);
                assert(took == (row.want_ret != 0));
            } else {
                const int found = fight.corpse_near(10.f, 10.f, d2d::rules::ServerStartFunction::kRaiseSkeleton);
                assert((found >= 0) == (row.want_ret != 0));
            }
            ++replayed;
        } else if (row.kind == kKindAlive) {
            if (row.null_unit || row.unit_type != 1) {
                ++skipped;
                continue;
            }
            // Game.exe FUN_005541b0 returns 1=dead/gone, 0=alive; mode-only (HP ignored).
            fight.monsters.push_back(make_mon(1, 10, mode_name(row.mode), 0, row.gone != 0, 11.f, 10.f));
            Fight::Hero::Pet pet = make_breathing_pet(10.f, 10.f, 0, -1);
            fight.pet_breath(pet, kNowMs);
            const bool fired = !fight.missiles.empty();
            assert(fired == (row.want_ret == 0));
            ++replayed;
        } else if (row.kind == kKindRaiseLook) {
            if (row.null_unit) {
                ++skipped;
                continue;
            }
            data.mon_bin.clear();  // empty mon_bin falls back to raw IDs
            const int id = fight.summon_one(raise, row.cls, 3, fight.calc_env(), 10.f, 10.f, kNowMs);
            assert(id >= 0);
            const auto& pet = owner.pets.back();
            // raised_look with mastery=5, lvl=3, par[0]=50:
            // - skeleton (0x16b): consumes owner seed, pet.variant == 0, look[5] == 2 (kLookRows[5][8]).
            // - mage (0x16c): consumes owner seed, look[11] == look[12] == pet.variant, look[5] == 0.
            // - other: leaves owner seed untouched, pet.variant == 0, look[5] == 0.
            if (row.want_ret == 2) {
                assert(owner.seed.low != 0x12345678u);
                assert(pet.variant >= 0 && pet.variant <= 3);
                assert(pet.monster.look[11] == std::uint8_t(pet.variant));
                assert(pet.monster.look[12] == std::uint8_t(pet.variant));
                assert(pet.monster.look[5] == 0);
            } else if (row.want_ret == 1) {
                assert(owner.seed.low != 0x12345678u);
                assert(pet.variant == 0);
                assert(pet.monster.look[5] == 2);
            } else {
                assert(owner.seed.low == 0x12345678u);
                assert(pet.variant == 0);
                assert(pet.monster.look[5] == 0);
            }
            ++replayed;
        } else if (row.kind == kKindDualWield) {
            if (row.null_unit || row.unit_type != 1) {
                ++skipped;
                continue;
            }
            data.mon_bin.clear();
            const int id = fight.summon_one(shadow, row.cls, 1, fight.calc_env(), 10.f, 10.f, kNowMs);
            if (row.cls < 0 || std::size_t(row.cls) >= data.monsters.types.size()) {
                assert(id == -1);
            } else {
                assert(id >= 0);
                const auto& pet = owner.pets.back();
                if (row.want_ret != 0) {
                    assert(pet.made_attack_rate == expected_dual_wield_rate());
                } else {
                    assert(pet.made_attack_rate == expected_single_wield_rate());
                }
            }
            ++replayed;
        } else if (row.kind == kKindTargetPos) {
            // FUN_0056d2c0 hash-table lookup verified directly by tools/emu/summons_corpse_bin.py.
            ++skipped;
        }
    }
    return { replayed, skipped };
}

void run_behavioral_checks(Fight& fight, Fight::Hero& owner, GameData& data) {
    const auto& raise = data.skills.rows[kRaiseSkillId];
    const auto& shadow = data.skills.rows[kShadowSkillId];

    // 1. corpse_takes bounds-checks negative and OOB corpse.type.
    fight.monsters.clear();
    assert(!fight.corpse_takes(d2d::rules::ServerStartFunction::kRaiseSkeleton, make_mon(1, -1, "DD", 0, false, 10.f, 10.f)));
    assert(!fight.corpse_takes(d2d::rules::ServerStartFunction::kCorpseBlast, make_mon(2, 9999, "DD", 0, false, 10.f, 10.f)));
    assert(!fight.corpse_takes(d2d::rules::ServerStartFunction::kRevive, make_mon(3, int(data.monsters.types.size()), "DD", 0, false, 10.f, 10.f)));

    // 2. corpse_near uses usable_corpse(): accepts DD with hp > 0, rejects gone DD.
    fight.monsters.clear();
    fight.monsters.push_back(make_mon(10, 10, "DD", 0, true, 10.2f, 10.f));   // gone -> skipped
    fight.monsters.push_back(make_mon(11, 10, "DD", 15, false, 10.5f, 10.f)); // hp > 0 but DD & !gone -> chosen
    assert(fight.corpse_near(10.f, 10.f, d2d::rules::ServerStartFunction::kRaiseSkeleton) == 1);

    // 3. summon_one bounds-checks type against monsters.types and mon_npc.
    owner.pets.clear();
    assert(fight.summon_one(raise, -5, 1, fight.calc_env(), 10.f, 10.f, kNowMs) == -1);
    assert(fight.summon_one(raise, int(data.monsters.types.size()), 1, fight.calc_env(), 10.f, 10.f, kNowMs) == -1);
    assert(fight.summon_one(raise, 9999, 1, fight.calc_env(), 10.f, 10.f, kNowMs) == -1);
    // Row 0x16b is past mon_npc.size() (20), must not OOB crash.
    assert(fight.summon_one(raise, 0x16B, 1, fight.calc_env(), 10.f, 10.f, kNowMs) >= 0);

    // 4. mon_bin remapping for Raise Skeleton (0x16b/0x16c) and Shadow dual-wield (0x1a1/0x1a2).
    data.mon_bin.assign(0x1B0, 0);
    data.mon_bin[0x16B] = 10;
    data.mon_bin[0x16C] = 99;  // distinct from row 10
    data.mon_bin[0x1A1] = 10;
    data.mon_bin[0x1A2] = 99;  // distinct from row 10
    // Remapped row 10 runs raised_look as skeleton; unmapped raw 0x16b leaves owner seed untouched.
    owner.pets.clear();
    owner.seed = d2d::rules::Rng{ 0x12345678u };
    owner.seed.high = 0;
    assert(fight.summon_one(raise, 10, 3, fight.calc_env(), 10.f, 10.f, kNowMs) >= 0);
    assert(owner.seed.low != 0x12345678u);
    assert(owner.pets.back().monster.look[5] == 2);
    owner.seed = d2d::rules::Rng{ 0x12345678u };
    owner.seed.high = 0;
    assert(fight.summon_one(raise, 0x16B, 3, fight.calc_env(), 10.f, 10.f, kNowMs) >= 0);
    assert(owner.seed.low == 0x12345678u);
    assert(owner.pets.back().monster.look[5] == 0);
    // Remapped row 10 as mage (0x16c); unmapped raw 0x16c leaves owner seed untouched.
    data.mon_bin[0x16B] = 99;
    data.mon_bin[0x16C] = 10;
    owner.seed = d2d::rules::Rng{ 0x12345678u };
    owner.seed.high = 0;
    assert(fight.summon_one(raise, 10, 3, fight.calc_env(), 10.f, 10.f, kNowMs) >= 0);
    assert(owner.seed.low != 0x12345678u);
    assert(owner.pets.back().monster.look[11] == std::uint8_t(owner.pets.back().variant));
    assert(owner.pets.back().monster.look[12] == std::uint8_t(owner.pets.back().variant));
    assert(owner.pets.back().monster.look[5] == 0);
    owner.seed = d2d::rules::Rng{ 0x12345678u };
    owner.seed.high = 0;
    assert(fight.summon_one(raise, 0x16C, 3, fight.calc_env(), 10.f, 10.f, kNowMs) >= 0);
    assert(owner.seed.low == 0x12345678u);
    assert(owner.pets.back().monster.look[5] == 0);
    // Remapped row 10 via 0x1a1 gets Shadow dual-wield averaging; unmapped raw 0x1a1 does NOT.
    owner.pets.clear();
    assert(fight.summon_one(shadow, 10, 1, fight.calc_env(), 10.f, 10.f, kNowMs) >= 0);
    assert(owner.pets.back().made_attack_rate == expected_dual_wield_rate());
    assert(fight.summon_one(shadow, 0x1A1, 1, fight.calc_env(), 10.f, 10.f, kNowMs) >= 0);
    assert(owner.pets.back().made_attack_rate == expected_single_wield_rate());
    // Remapped row 10 via 0x1a2 independently gets Shadow dual-wield averaging; unmapped raw 0x1a2 does NOT.
    data.mon_bin[0x1A1] = 99;
    data.mon_bin[0x1A2] = 10;
    assert(fight.summon_one(shadow, 10, 1, fight.calc_env(), 10.f, 10.f, kNowMs) >= 0);
    assert(owner.pets.back().made_attack_rate == expected_dual_wield_rate());
    assert(fight.summon_one(shadow, 0x1A2, 1, fight.calc_env(), 10.f, 10.f, kNowMs) >= 0);
    assert(owner.pets.back().made_attack_rate == expected_single_wield_rate());
    // Short mon_bin skips raw 0x16b/0x16c and raw 0x1a1/0x1a2 (no fallback to raw IDs).
    data.mon_bin.assign(5, 0);
    owner.seed = d2d::rules::Rng{ 0x12345678u };
    owner.seed.high = 0;
    assert(fight.summon_one(raise, 0x16B, 3, fight.calc_env(), 10.f, 10.f, kNowMs) >= 0);
    assert(owner.seed.low == 0x12345678u);
    assert(owner.pets.back().monster.look[5] == 0);
    assert(fight.summon_one(shadow, 0x1A1, 1, fight.calc_env(), 10.f, 10.f, kNowMs) >= 0);
    assert(owner.pets.back().made_attack_rate == expected_single_wield_rate());
    data.mon_bin.clear();

    // 5. pet_breath: target_hero >= 0 ignores stale/OOB/dead pet.target.
    fight.monsters.clear();
    fight.monsters.push_back(make_mon(1, 10, "DD", 0, true, 12.f, 10.f));
    fight.missiles.clear();
    Fight::Hero foe_hero;
    foe_hero.id = 99;
    foe_hero.player.x = 12.f;
    foe_hero.player.y = 10.f;
    fight.heroes.push_back(&foe_hero);
    Fight::Hero::Pet hero_pet = make_breathing_pet(10.f, 10.f, 999, 99);
    fight.pet_breath(hero_pet, kNowMs);
    assert(!fight.missiles.empty());
    fight.heroes.pop_back();

    // 6. pet_breath: OOB pet.target with target_hero < 0 fails safely without firing.
    fight.monsters.clear();
    fight.missiles.clear();
    Fight::Hero::Pet oob_pet = make_breathing_pet(10.f, 10.f, 777, -1);
    fight.pet_breath(oob_pet, kNowMs);
    assert(fight.missiles.empty());
    assert(oob_pet.monster.breath == -1);
}

}  // namespace

int main() try {
    d2d::test::TestData fixtures;
    auto& data = fixtures.data;
    init_data(data);

    Level level = make_level();
    World world(&data, -1, -1);
    world.level = &level;
    world.fight.enter(&level);
    auto& owner = *world.actor;
    owner.id = 1;
    owner.character.character_class = 2;  // Necromancer
    owner.character.stats.values[d2d::d2s::kLevel] = 30;
    owner.player.x = 10.f;
    owner.player.y = 10.f;
    auto& fight = world.fight;
    fight.skill_level = [](int id) { return id == kSkeletonMasterySkillId ? 5 : 0; };
    fight.skill_base = fight.skill_level;

    const auto [replayed, skipped] = replay_oracle_cases(fight, owner, data);
    assert(replayed == 22 && skipped == 18 && replayed + skipped == int(std::size(kCases)));
    run_behavioral_checks(fight, owner, data);
    std::printf("test_summons_corpse_bin: ok (%d replayed, %d skipped, 6 behavioral checks)\n", replayed, skipped);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_summons_corpse_bin: %s\n", error.what());
    return 1;
}
