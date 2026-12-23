// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d strike.cpp fidelity regression test:
// - Fight::land Prevent Monster Heal (FUN_0057d810): translates target.type
//   through mon_bin before excluding ubers 0x2c0..0x2c5 (704..709)
// - Fight::land Life Tap (FUN_005c61e0 -> FUN_005541b0), merc leech, struck_by
//   (FUN_00621d50), and Fight::struck_event: mode-only liveness (!gone && !DT && !DD)
// - Fight::land bounds-checks monster_index and target.type across chill, stun,
//   and item_slow; Fight::cast guards switch_ai lookup
// Zero-MPQ regression test using d2d::test::TestData.

#include <ai/units.hpp>
#include <character.hpp>
#include <combat.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string_view>
#include <utility>

using namespace d2d::game;

namespace {

struct StrikeOracleCase {
    int kind;
    int unit_type;
    int cls;
    int mode;
    int hit_points;
    int gone;
    int has_pmh;
    int phys;
    int want_ret;
    const char* name;
};

constexpr StrikeOracleCase kCases[] = {
#include "../strike_land_hooks_cases.inc"
};

constexpr int kKindPmh = 0;
constexpr int kKindLifeTap = 1;
constexpr int kKindLive = 2;

constexpr int kModeDT = 0;
constexpr int kModeDD = 12;

constexpr int kTableSize = 0x2D0;
constexpr int kLifeTapSkillId = 82;
constexpr std::uint32_t kNowMs = 10000;
constexpr std::uint32_t kPmhDurationMs = 120'000u * 40;

std::string_view mode_name(int mode) {
    if (mode == kModeDT) return "DT";
    if (mode == kModeDD) return "DD";
    return "NU";
}

d2d::rules::MonType make_mon_type(int base_row) {
    d2d::rules::MonType type_info;
    type_info.id = "mon";
    type_info.base = base_row;
    type_info.level = { 10, 10, 10 };
    type_info.killable = true;
    type_info.velocity = 6;
    for (auto& diff : type_info.diff) {
        diff.min_hp = diff.max_hp = 100;
        diff.cold_effect = -50;
    }
    return type_info;
}

void populate_identity_data(GameData& data) {
    data.monsters.types.resize(kTableSize);
    data.mon_npc.resize(kTableSize);
    data.mon_bin.resize(kTableSize);
    for (int idx = 0; idx < kTableSize; ++idx) {
        data.monsters.types[std::size_t(idx)] = make_mon_type(idx);
        data.mon_bin[std::size_t(idx)] = std::size_t(idx);
        data.mon_npc[std::size_t(idx)].name = "Fixture";
    }
    d2d::rules::Skill life_tap;
    life_tap.id = kLifeTapSkillId;
    life_tap.auratarget = "lifetap";
    life_tap.calc[0].code.push_back({ d2d::rules::Calc::Const, 50 });
    data.skills.rows.resize(kLifeTapSkillId + 1);
    data.skills.rows[kLifeTapSkillId] = std::move(life_tap);
    data.cold_divisor = { 1, 2, 4 };
}

Monster make_monster_fixture(int type, int mode, int hit_points, int gone, int id = 10) {
    Monster mon;
    mon.type = type;
    mon.id = id;
    mon.align = 0;
    mon.hit_points = hit_points;
    mon.life_frac = 0;
    mon.stats.hit_points = 100;
    mon.max_life_frac = 0;
    mon.killable = true;
    mon.mode = mode_name(mode);
    mon.gone = gone != 0;
    mon.npc.name = "Target";
    return mon;
}

Character make_hero_fixture(int life_points = 10) {
    Character character;
    character.character_class = d2d::d2s::kNecromancer;
    character.name = "Tester";
    character.stats.values[d2d::d2s::kStr] = 20;
    character.stats.values[d2d::d2s::kDex] = 20;
    character.stats.values[d2d::d2s::kLevel] = 10;
    character.stats.values[d2d::d2s::kMaxLife] = 100 * 256;
    character.stats.values[d2d::d2s::kLife] = std::int64_t(life_points) * 256;
    return character;
}

int replay_oracle_case(const StrikeOracleCase& spec) {
    d2d::test::TestData fixtures;
    populate_identity_data(fixtures.data);
    Character character = make_hero_fixture(spec.kind == kKindLifeTap && spec.unit_type == 0 && spec.mode == kModeDT ? 0 : 10);
    World world(&fixtures.data, -1, -1);
    world.enter(character);
    auto& fight = world.fight;

    if (spec.kind == kKindPmh) {
        Monster target = make_monster_fixture(spec.cls, 1, 100, 0, 20);
        fight.monsters.push_back(std::move(target));
        const bool by_player = spec.unit_type == 0;
        const int striker = by_player ? fight.player_foe_id() : 999;
        const d2d::rules::Blow blow{ .hit = true, .damage = 1, .prevent_heal = spec.has_pmh != 0 };
        static_cast<void>(fight.land(0, blow, by_player, kNowMs, striker));
        return fight.monsters[0].no_heal_until == kNowMs + kPmhDurationMs ? 1 : 0;
    }

    if (spec.kind == kKindLifeTap) {
        Monster target = make_monster_fixture(0x20, 1, 100, 0, 30);
        target.curse = { kLifeTapSkillId, 1, kNowMs + 10000 };
        fight.monsters.push_back(std::move(target));
        const d2d::rules::Blow blow{ .hit = true, .damage = 1, .phys_fine = spec.phys };
        if (spec.unit_type == 0) {
            const std::int64_t before = world.actor->character.stats.values[d2d::d2s::kLife];
            static_cast<void>(fight.land(0, blow, true, kNowMs, fight.player_foe_id()));
            const std::int64_t after = world.actor->character.stats.values[d2d::d2s::kLife];
            return after > before ? 1 : 0;
        }
        auto& pet = world.actor->pets.emplace_back();
        if (spec.hit_points == 0 && spec.mode == 1) {
            pet.monster = make_monster_fixture(0x20, spec.mode, 1, spec.gone, 777);
            pet.monster.set_life_fine(128);
        } else {
            pet.monster = make_monster_fixture(0x20, spec.mode, 10, spec.gone, 777);
        }
        const int before = pet.monster.life_fine();
        static_cast<void>(fight.land(0, blow, false, kNowMs, pet.monster.id));
        const int after = pet.monster.life_fine();
        return after > before ? 1 : 0;
    }

    assert(spec.kind == kKindLive);
    const int live_hp = spec.mode == kModeDT || spec.mode == kModeDD ? 10 : spec.hit_points;
    Monster target = make_monster_fixture(0x20, spec.mode, live_hp, spec.gone, 40);
    fight.struck_event(target, false);
    return target.struck_event ? 1 : 0;
}

void check_shifted_mon_bin_pmh() {
    d2d::test::TestData fixtures;
    auto& data = fixtures.data;
    constexpr int kShiftedRows = kTableSize + 1;
    data.monsters.types.resize(kShiftedRows);
    data.mon_npc.resize(kShiftedRows);
    data.mon_bin.resize(kTableSize);
    for (int idx = 0; idx < kShiftedRows; ++idx) {
        data.monsters.types[std::size_t(idx)] = make_mon_type(idx);
        data.mon_npc[std::size_t(idx)].name = "Shifted";
    }
    for (int bin_id = 0; bin_id < kTableSize; ++bin_id) {
        data.mon_bin[std::size_t(bin_id)] = std::size_t(bin_id < 0x19A ? bin_id : bin_id + 1);
    }

    Character character = make_hero_fixture();
    World world(&data, -1, -1);
    world.enter(character);
    auto& fight = world.fight;
    const d2d::rules::Blow blow{ .hit = true, .damage = 1, .prevent_heal = true };

    // bin 0x2bf (703, non-uber) lives at txt row 0x2c0 (704) -> PMH must apply.
    // bin 0x2c0 (704, uber) lives at txt row 0x2c1 (705) -> PMH must NOT apply.
    // bin 0x2c5 (709, uber) lives at txt row 0x2c6 (710) -> PMH must NOT apply.
    fight.monsters.push_back(make_monster_fixture(0x2C0, 1, 100, 0, 1));
    fight.monsters.push_back(make_monster_fixture(0x2C1, 1, 100, 0, 2));
    fight.monsters.push_back(make_monster_fixture(0x2C6, 1, 100, 0, 3));
    for (std::size_t idx = 0; idx < 3; ++idx) {
        static_cast<void>(fight.land(idx, blow, true, kNowMs, fight.player_foe_id()));
    }
    assert(fight.monsters[0].no_heal_until == kNowMs + kPmhDurationMs);
    assert(fight.monsters[1].no_heal_until == 0);
    assert(fight.monsters[2].no_heal_until == 0);
}

void check_subpoint_merc_leech_and_lifetap() {
    d2d::test::TestData fixtures;
    populate_identity_data(fixtures.data);
    Character character = make_hero_fixture();
    World world(&fixtures.data, -1, -1);
    world.enter(character);
    auto& fight = world.fight;

    Monster merc = make_monster_fixture(0x20, 1, 0, 0, 500);
    world.actor->merc = std::move(merc);
    world.actor->merc_st.life = 100;
    Monster target = make_monster_fixture(0x20, 1, 100, 0, 501);
    target.curse = { kLifeTapSkillId, 1, kNowMs + 10000 };
    fight.monsters.push_back(std::move(target));
    const d2d::rules::Blow blow{ .hit = true, .damage = 1, .life = 512, .phys_fine = 512 };
    static_cast<void>(fight.land(0, blow, true, kNowMs, fight.merc_foe_id()));
    // 512 from leech + 256 (50% of phys_fine 512) from Life Tap.
    assert(world.actor->merc->life_fine() == 768);

    // A dying merc (DT) with positive HP must NOT heal from leech or Life Tap.
    world.actor->merc->mode = "DT";
    world.actor->merc->hit_points = 10;
    world.actor->merc->life_frac = 0;
    const int before_dt = world.actor->merc->life_fine();
    static_cast<void>(fight.land(0, blow, true, kNowMs, fight.merc_foe_id()));
    assert(world.actor->merc->life_fine() == before_dt);
}

void check_oob_safety() {
    d2d::test::TestData fixtures;
    populate_identity_data(fixtures.data);
    Character character = make_hero_fixture();
    World world(&fixtures.data, -1, -1);
    world.enter(character);
    auto& fight = world.fight;

    const d2d::rules::Blow blow{
        .hit = true,
        .knockback = true,
        .slow = 25,
        .damage = 1,
        .chill_ticks = 10,
        .stun_ticks = 10,
    };
    const bool oob_index = fight.land(99, blow, true, kNowMs, fight.player_foe_id());
    assert(!oob_index);

    for (const int bad_type : { -1, 999 }) {
        fight.monsters.clear();
        fight.monsters.push_back(make_monster_fixture(bad_type, 1, 100, 0, 600 + bad_type));
        const bool landed = fight.land(0, blow, true, kNowMs, fight.player_foe_id());
        assert(landed);
        fight.struck_event(fight.monsters[0], true);
    }
}

}  // namespace

int main() try {
    std::size_t replayed = 0;
    for (const auto& spec : kCases) {
        const int got = replay_oracle_case(spec);
        if (got != spec.want_ret) {
            std::fprintf(stderr, "FAIL %s: got=%d want=%d\n", spec.name, got, spec.want_ret);
            return 1;
        }
        ++replayed;
    }
    assert(replayed == std::size(kCases));
    check_shifted_mon_bin_pmh();
    check_subpoint_merc_leech_and_lifetap();
    check_oob_safety();
    std::printf("strike land hooks: %zu oracle cases replayed (0 skipped), 3 behavioral checks passed\n", replayed);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_strike_land_hooks: %s\n", error.what());
    return 1;
}
