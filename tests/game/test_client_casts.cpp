// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d client cast sight verification (Issue #1271):
// - FUN_004f2790 (cltdo 8): Mind Blast ring (cltmissilea + sub cltmissileb)
// - FUN_004f3530 (cltdo 30): Curse ring (cursecenter + sub a + max(range-3, 2))
// - FUN_004f3810 (cltst 19): Bone Spear / Teeth start sight bounds checks
// - FUN_004f3870 / FUN_004f38d0 / FUN_004f3c80 / FUN_004f3e50 / FUN_004f3ce0:
//   corpse sight start/do wrappers and bounds checks (incl. corpse.type < types.size()
//   and !level guard in Fight::corpse_sights)
// - FUN_004f4000 (cltst 24): Revive sight size mapping (1->b, 3->c, else a)
//   and corpse.type bounds check
// Zero-MPQ test using d2d::test::TestData.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <string>
#include <string_view>
#include <utility>

using namespace d2d::game;

namespace {

struct ClientCastCase {
    int kind;
    int skill_id;
    int mon_cls;
    int size_or_range;
    int flag;
    int want_ret;
    int want_count;
    int want_id;
    int want_extra;
    const char* name;
};

constexpr ClientCastCase kCases[] = {
#include "../client_casts_cases.inc"
};

constexpr int kKindMindRing = 0;
constexpr int kKindCurseRing = 1;
constexpr int kKindBoneStart = 2;
constexpr int kKindCorpseSt = 3;
constexpr int kKindRaiseDo = 4;
constexpr int kKindCeWrap = 5;
constexpr int kKindPeDo = 7;
constexpr int kKindReviveSt = 8;

constexpr std::uint32_t kNowMs = 1000;
constexpr int kMisA = 10;
constexpr int kMisB = 20;
constexpr int kMisC = 30;
constexpr int kCurseCenter = 0xBF;

std::string_view missile_name_for(int id) {
    if (id == kMisA) return "mis_a";
    if (id == kMisB) return "mis_b";
    if (id == kMisC) return "mis_c";
    if (id == kCurseCenter) return "cursecenter";
    return "";
}

void add_missile(GameData& data, const char* name, int id) {
    GameData::MissileInfo info;
    info.name = name;
    info.id = id;
    info.range = 10;
    info.hitshift = 8;
    data.missiles.emplace(name, std::move(info));
}

void populate_data(GameData& data) {
    add_missile(data, "mis_a", kMisA);
    add_missile(data, "mis_b", kMisB);
    add_missile(data, "mis_c", kMisC);
    add_missile(data, "cursecenter", kCurseCenter);
    data.monsters.types.resize(16);
    for (auto& type_info : data.monsters.types) {
        type_info.id = "fixture";
        type_info.size = 2;
        type_info.small = false;
        type_info.large = false;
    }
    data.monsters.types[1].size = 1;
    data.monsters.types[2].size = 2;
    data.monsters.types[3].size = 3;
}

Level make_open_level(int tiles = 20) {
    Level field;
    field.id = 1;
    field.ds1 = d2d::ds1::Map(tiles, tiles, 1, 1);
    field.walk.assign(std::size_t(tiles * 5) * std::size_t(tiles * 5), std::uint16_t(0));
    field.rooms.push_back({ .x = 0, .y = 0, .width = tiles, .height = tiles });
    return field;
}

d2d::rules::Skill make_skill(int clt_st, int clt_do, bool valid_a = true, bool valid_c = true) {
    d2d::rules::Skill skill;
    skill.id = 3;
    skill.clt_st_func = clt_st;
    skill.clt_do_func = clt_do;
    skill.clt_missile_abc = { valid_a ? "mis_a" : "", "mis_b", valid_c ? "mis_c" : "" };
    return skill;
}

void replay_oracle_cases() {
    int replayed = 0;

    for (const auto& spec : kCases) {
        d2d::test::TestData fixtures;
        populate_data(fixtures.data);
        Level field = make_open_level();
        World world(&fixtures.data, -1, -1);
        world.level = &field;
        auto& fight = world.fight;
        fight.mon_level = &field;

        if (spec.kind == kKindMindRing || spec.kind == kKindCurseRing) {
            const bool curse = spec.kind == kKindCurseRing;
            const auto skill = make_skill(0, curse ? 30 : 8);
            fight.ring_sight(skill, 5, spec.size_or_range, 10.5f, 10.5f, kNowMs);
            assert(fight.pending.size() == std::size_t(spec.want_count));
            assert(fight.pending[0].info && fight.pending[0].info->name == missile_name_for(spec.want_id));
            assert(fight.pending[0].sub && fight.pending[0].sub->name == (curse ? "mis_a" : "mis_b"));
            assert(fight.pending[0].clt_count[0] == spec.want_extra);
            ++replayed;
            continue;
        }

        if (spec.kind == kKindBoneStart) {
            const auto skill = make_skill(19, 0, true, spec.skill_id == 3);
            fight.start_sights(skill, 5, 10.5f, 10.5f, 12.5f, 10.5f, kNowMs);
            assert(fight.pending.size() == std::size_t(spec.want_count));
            if (spec.want_count > 0) assert(fight.pending[0].info && fight.pending[0].info->name == missile_name_for(spec.want_id));
            ++replayed;
            continue;
        }

        if (spec.kind == kKindRaiseDo) {
            const auto skill = make_skill(0, 31, spec.flag != 0);
            Monster corpse;
            corpse.type = 2;
            corpse.unit.x = 10.5f;
            corpse.unit.y = 10.5f;
            d2d::rules::Rng seed{ 42 };
            fight.corpse_sights(skill, 5, corpse, seed, kNowMs);
            assert(fight.pending.size() == std::size_t(spec.want_count));
            if (spec.want_count > 0) assert(fight.pending[0].info && fight.pending[0].info->name == missile_name_for(spec.want_id));
            ++replayed;
            continue;
        }

        if (spec.kind == kKindPeDo) {
            const auto skill = make_skill(0, 33);
            Monster corpse;
            corpse.type = spec.mon_cls;
            corpse.unit.x = 10.5f;
            corpse.unit.y = 10.5f;
            d2d::rules::Rng seed{ 42 };
            fight.corpse_sights(skill, 5, corpse, seed, kNowMs);
            assert(fight.pending.size() == std::size_t(spec.want_count));
            if (spec.want_count > 0) {
                assert(fight.pending[0].info && fight.pending[0].info->name == missile_name_for(spec.want_id));
                assert(fight.pending[1].info && fight.pending[1].info->name == missile_name_for(spec.want_extra));
                assert(fight.pending[1].level == 2);
            }
            ++replayed;
            continue;
        }

        if (spec.kind == kKindReviveSt) {
            const auto skill = make_skill(24, 0, true, spec.skill_id == 3);
            Monster corpse;
            corpse.type = spec.flag != 0 ? spec.size_or_range : -1;   // no MonStats2 record: a MonType always has its own
            corpse.unit.x = 10.5f;
            corpse.unit.y = 10.5f;
            fight.revive_sight(skill, 5, corpse, kNowMs);
            assert(fight.pending.size() == std::size_t(spec.want_count));
            if (spec.want_count > 0) {
                assert(fight.pending[0].info && fight.pending[0].info->name == missile_name_for(spec.want_id));
            }
            ++replayed;
            continue;
        }

        // The start and the do at the corpse it keeps (FUN_004f3870, FUN_004f3c80, FUN_004f3e50): Fight::do_sights.
        const auto skill = make_skill(0, spec.kind == kKindCorpseSt ? 31 : spec.kind == kKindCeWrap ? 32 : 33);
        if (spec.flag != 0) {
            Monster corpse;
            corpse.type = 2;
            corpse.mode = "DD";
            corpse.corpse_used = spec.flag == 2;
            corpse.unit.x = 10.5f;
            corpse.unit.y = 10.5f;
            fight.monsters.push_back(std::move(corpse));
        }
        world.actor->cast_x = 11.f;
        world.actor->cast_y = 10.5f;
        fight.do_sights(skill, kNowMs);
        assert(fight.pending.empty() == (spec.want_ret == 0));
        if (spec.want_ret != 0) assert(std::ranges::any_of(fight.pending, [](const Missile& shown) { return shown.x == 10.5f && shown.y == 10.5f; }));
        ++replayed;
    }

    assert(replayed == int(std::size(kCases)));
    std::printf("client casts: %d oracle cases replayed", replayed);
}

void verify_bounds_and_null_level_guards() {
    d2d::test::TestData fixtures;
    populate_data(fixtures.data);
    Level field = make_open_level();
    World world(&fixtures.data, -1, -1);
    world.level = &field;
    auto& fight = world.fight;
    d2d::rules::Rng seed{ 7 };

    const auto revive = make_skill(24, 0);
    const auto corpse_explode = make_skill(0, 32);
    for (const int bad_type : { -1, 16, 999 }) {
        Monster corpse;
        corpse.type = bad_type;
        corpse.unit.x = 10.5f;
        corpse.unit.y = 10.5f;
        fight.revive_sight(revive, 5, corpse, kNowMs);
        fight.corpse_sights(corpse_explode, 5, corpse, seed, kNowMs);
        fight.corpse_sights(make_skill(0, 33), 5, corpse, seed, kNowMs);
        assert(fight.pending.empty());
    }

    // Null level must return cleanly without dereferencing *level in corpse_sights.
    world.level = nullptr;
    Monster valid_corpse;
    valid_corpse.type = 2;
    valid_corpse.unit.x = 10.5f;
    valid_corpse.unit.y = 10.5f;
    fight.corpse_sights(corpse_explode, 5, valid_corpse, seed, kNowMs);
    assert(fight.pending.empty());
}

}  // namespace

int main() try {
    replay_oracle_cases();
    verify_bounds_and_null_level_guards();
    std::printf(", bounds and null-level checks passed\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
