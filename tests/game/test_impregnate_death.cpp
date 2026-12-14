// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Impregnate death painworm spawn (FUN_005d21b0 -> FUN_005b2490 -> FUN_0063ec70):
// - Clears impregnated state on death; alive hosts do not spawn.
// - Falls back to mon_bin[0x227] (painworm1) and "NU" when skill / summon / summode is absent or invalid.
// - Resolves level_monster starting from BaseId's NextInClass chain (FUN_0063ec70).
// - Spawns through real Fight::world without dangling summode string_view.
// Zero-MPQ regression test using d2d::test::TestData and tools/emu/impregnate_death.py cases.

#include <ai.hpp>
#include <ai/units.hpp>
#include <cues.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <loot.hpp>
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
#include <exception>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct ImpregnateCase {
    int has_statlist;
    int skill_id;
    int summon_val;
    int summode_val;
    int host_mode;
    int host_dead_flag;
    int room_valid;
    int num_mon;
    int mon0;
    int mon1;
    int lvl_ex;
    int want_cleared;
    int want_spawned;
    int want_cls;
    int want_mode;
    int want_radius;
    int want_flags;
};

constexpr ImpregnateCase kOracleCases[] = {
#include "../impregnate_death_cases.inc"
};

constexpr int kPainwormBase = 0x227;   // 551..555
constexpr int kAltBase = 10;           // 10..12
constexpr int kUnrelated = 20;
constexpr int kDefilerRaw = 0x222;     // 546 (putriddefiler1)
constexpr int kHostRaw = 453;
constexpr int kRowLimit = 565;
constexpr int kSkillCount = 16;
constexpr int kSkillImpregnate = 5;
constexpr int kArenaTiles = 20;

int d2d_row(int raw_cls) { return raw_cls + 1; }
float sub_centre(int sub) { return (float(sub) + 0.5f) / 5.f; }

std::string raw_cls_name(int raw_cls) {
    if (raw_cls >= 551 && raw_cls <= 555) return "painworm" + std::to_string(raw_cls - 550);
    if (raw_cls >= 10 && raw_cls <= 12) return "alt" + std::to_string(raw_cls - 9);
    if (raw_cls == kUnrelated) return "unrelated";
    return {};
}

const char* mode_token(int mode_id) {
    switch (mode_id) {
        case 0: return "DT";
        case 1: return "NU";
        case 8: return "S1";
        case 9: return "S2";
        case 15: return "RN";
        default: return "";
    }
}

Level make_arena(const ImpregnateCase& row) {
    Level arena;
    arena.id = d2d::rules::level_ids::kBloodyFoothills;
    arena.ds1 = d2d::ds1::Map(kArenaTiles, kArenaTiles, 0, 1);
    arena.walk.assign(std::size_t(kArenaTiles * 5 * kArenaTiles * 5), 0);
    // Room 0 covers tiles 0..10 x 0..10; host at (12, 12) tests room_valid == 0.
    arena.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 10, .height = 10 });
    if (row.num_mon >= 1 && row.mon0 > 0) arena.mon.mon.push_back(d2d_row(row.mon0));
    if (row.num_mon >= 2 && row.mon1 > 0) arena.mon.mon.push_back(d2d_row(row.mon1));
    return arena;
}

void build_fixture(d2d::test::TestData& fixture, const ImpregnateCase& row) {
    auto& data = fixture.data;
    // Shift mon_bin rows by +1 like LoD MPQs (stripped Expansion separator).
    data.mon_bin.assign(std::size_t(kRowLimit - 1), 0);
    for (int idx = 0; idx < kRowLimit - 1; ++idx) data.mon_bin[std::size_t(idx)] = std::size_t(d2d_row(idx));
    data.monsters.types.resize(std::size_t(kRowLimit));
    data.mon_npc.resize(std::size_t(kRowLimit));
    fixture.mon_level(1, 100, 10, 10, 10);
    fixture.area_level(d2d::rules::level_ids::kBloodyFoothills, { row.lvl_ex, row.lvl_ex, row.lvl_ex });

    auto define_type = [&](int raw_cls, const std::string& id, int raw_base, int next_raw, int lvl0) {
        const int row_id = d2d_row(raw_cls);
        auto& type = fixture.monster(row_id, id, d2d_row(raw_base), { lvl0, lvl0, lvl0 });
        type.next_in_class = next_raw >= 0 ? d2d_row(next_raw) : -1;
        type.ai_name = "UntracedTestAI";
        type.size = 2;
        type.killable = true;
        type.can_walk = true;
        data.mon_npc[std::size_t(row_id)].shape = UnitShape::monster(2, false, false, false);
    };

    for (int step = 0; step < 5; ++step) {
        const int raw = kPainwormBase + step;
        define_type(raw, "painworm" + std::to_string(step + 1), kPainwormBase, step < 4 ? raw + 1 : -1, 30 + step * 5);
    }
    for (int step = 0; step < 3; ++step) {
        const int raw = kAltBase + step;
        define_type(raw, "alt" + std::to_string(step + 1), kAltBase, step < 2 ? raw + 1 : -1, 10 + step * 10);
    }
    define_type(kUnrelated, "unrelated", kUnrelated, -1, 15);
    define_type(kHostRaw, "hostmon", kHostRaw, -1, 20);
    define_type(kDefilerRaw, "putriddefiler1", kDefilerRaw, -1, 40);

    if (row.has_statlist && row.skill_id == kSkillImpregnate) {
        auto& imp = fixture.skill(kSkillImpregnate, "CustomImpregnate");
        imp.srvdofunc = d2d::rules::ServerDoFunction::kImpregnate;
        imp.summon = (row.summon_val > 0 && row.summon_val < 560) ? raw_cls_name(row.summon_val) : "missing_mon";
        imp.summode = mode_token(row.summode_val);
    }
}

void run_oracle_case(const ImpregnateCase& row) {
    d2d::test::TestData fixture;
    build_fixture(fixture, row);
    const auto& data = fixture.data;
    const Level arena = make_arena(row);
    d2d::rules::Rng rng(11);
    Cues cues;
    cues.game_data = &data;
    Loot loot{ &data, &arena, rng, cues };
    loot.ground_level = &arena;
    Fight fight{ &data, &arena, rng, loot, cues };
    Fight::Hero hero;
    hero.character.stats.values[d2d::d2s::kMaxLife] = std::int64_t{ 200 } << 8;
    hero.character.stats.values[d2d::d2s::kLife] = std::int64_t{ 200 } << 8;
    hero.player.x = sub_centre(row.room_valid ? 20 : 60);
    hero.player.y = sub_centre(row.room_valid ? 20 : 60);
    fight.heroes.push_back(&hero);
    fight.act_as(hero);
    fight.enter(&arena);

    auto& lvl_state = fight.spawning.levels[&arena];
    lvl_state.rooms_up.assign(arena.rooms.size(), true);
    lvl_state.room_seeds.assign(arena.rooms.size(), d2d::rules::Rng(0x9876));

    d2d::rules::Rng spawn(0x5eed);
    const int sub_x = row.room_valid ? 25 : 65;   // (65, 65) in tiles is (13, 13), outside room 0..10
    const int sub_y = row.room_valid ? 25 : 65;
    Monster host = make_monster(data, d2d_row(kHostRaw), sub_centre(sub_x), sub_centre(sub_y), spawn, 0);
    host.id = 1;
    host.impregnated = true;
    host.impregnate_skill = (row.has_statlist && row.skill_id >= 0 && row.skill_id < kSkillCount) ? row.skill_id : -1;
    const bool dead = row.host_mode == 0 || row.host_mode == 12 || row.host_dead_flag != 0;
    if (dead) {
        host.hit_points = 0;
        host.mode = row.host_mode == 0 ? "DT" : "DD";
    } else {
        host.next_act = ~0u;
    }
    fight.monsters.push_back(std::move(host));

    const Crowd crowd;
    fight.world(true, 1000, 0.04f, crowd);

    if (row.want_spawned) {
        assert(fight.monsters.size() == 2);
        const auto& young = fight.monsters[1];
        assert(young.type == d2d_row(row.want_cls));
        assert(young.mode == mode_token(row.want_mode));
        assert(young.aware);
        assert(!fight.monsters[0].impregnated);
    } else {
        assert(fight.monsters.size() == 1);
        assert(fight.monsters[0].impregnated == (!dead));
    }
}

void test_cast_skill_tracking_and_short_mon_bin() {
    ImpregnateCase base = kOracleCases[0];
    base.skill_id = kSkillImpregnate;
    base.summon_val = kAltBase;
    base.summode_val = 9;   // "S2"
    base.lvl_ex = 5;
    d2d::test::TestData fixture;
    build_fixture(fixture, base);
    // Give putriddefiler1 Fallen AI only for cast test; host stays UntracedTestAI.
    fixture.data.monsters.types[std::size_t(d2d_row(kDefilerRaw))].ai_name = "Fallen";
    const auto& data = fixture.data;
    const Level arena = make_arena(base);
    d2d::rules::Rng rng(17);
    Cues cues;
    cues.game_data = &data;
    Loot loot{ &data, &arena, rng, cues };
    loot.ground_level = &arena;
    Fight fight{ &data, &arena, rng, loot, cues };
    Fight::Hero hero;
    hero.character.stats.values[d2d::d2s::kMaxLife] = std::int64_t{ 200 } << 8;
    hero.character.stats.values[d2d::d2s::kLife] = std::int64_t{ 200 } << 8;
    hero.player.x = sub_centre(20);
    hero.player.y = sub_centre(20);
    fight.heroes.push_back(&hero);
    fight.act_as(hero);
    fight.enter(&arena);
    auto& lvl_state = fight.spawning.levels[&arena];
    lvl_state.rooms_up.assign(arena.rooms.size(), true);
    lvl_state.room_seeds.assign(arena.rooms.size(), d2d::rules::Rng(0x3333));

    d2d::rules::Rng spawn(0x2222);
    Monster caster = make_monster(data, d2d_row(kDefilerRaw), sub_centre(22), sub_centre(22), spawn, 0);
    caster.id = 10;
    caster.skill = kSkillImpregnate;
    caster.skill_unit = 1;
    caster.mode = "SC";
    caster.struck = false;
    caster.scheduled_action_ms = 80;
    caster.next_act = ~0u;

    Monster host = make_monster(data, d2d_row(kHostRaw), sub_centre(26), sub_centre(26), spawn, 0);
    host.id = 11;
    host.next_act = ~0u;
    fight.monsters.push_back(std::move(caster));
    fight.monsters.push_back(std::move(host));

    const Crowd crowd;
    std::array<Foe, 1> foes{};
    foes[0].x = sub_centre(20);
    foes[0].y = sub_centre(20);
    foes[0].size = 2;
    foes[0].alive = true;
    std::vector<Missile> shots;
    monster_update(data, arena, fight.monsters[0], foes, rng, 80, 0.04f, crowd, shots, fight.monsters);
    assert(fight.monsters[1].impregnated && fight.monsters[1].impregnate_skill == kSkillImpregnate);

    fight.monsters[1].hit_points = 0;
    fight.monsters[1].mode = "DT";
    fight.world(true, 120, 0.04f, crowd);
    assert(fight.monsters.size() == 3);
    assert(fight.monsters[2].type == d2d_row(kAltBase));
    assert(fight.monsters[2].mode == "S2");

    // Mixed-case summon ("Alt1" -> "alt1") resolves via Monsters::row, and invalid string summode ("bad") falls back to "NU".
    auto& recorded = fixture.data.skills.rows[kSkillImpregnate];
    recorded.summon = "Alt1";
    recorded.summode = "bad";
    Monster second_host = make_monster(data, d2d_row(kHostRaw), sub_centre(26), sub_centre(26), spawn, 0);
    second_host.id = 12;
    second_host.hit_points = 0;
    second_host.mode = "DD";
    second_host.impregnated = true;
    second_host.impregnate_skill = kSkillImpregnate;
    fight.monsters.push_back(std::move(second_host));
    fight.world(true, 140, 0.04f, crowd);
    assert(fight.monsters.size() == 5);
    assert(fight.monsters[4].type == d2d_row(kAltBase));
    assert(fight.monsters[4].mode == "NU");

    // Short mon_bin (< 0x227) with no Impregnate summon must safely skip without OOB access.
    d2d::test::TestData short_fix;
    build_fixture(short_fix, base);
    short_fix.data.mon_bin.resize(4);
    short_fix.data.skills.rows.clear();
    short_fix.data.skills.by_name.clear();
    const Level short_arena = make_arena(base);
    Cues short_cues;
    short_cues.game_data = &short_fix.data;
    Loot short_loot{ &short_fix.data, &short_arena, rng, short_cues };
    Fight short_fight{ &short_fix.data, &short_arena, rng, short_loot, short_cues };
    short_fight.heroes.push_back(&hero);
    short_fight.act_as(hero);
    short_fight.enter(&short_arena);
    auto& short_state = short_fight.spawning.levels[&short_arena];
    short_state.rooms_up.assign(short_arena.rooms.size(), true);
    short_state.room_seeds.assign(short_arena.rooms.size(), d2d::rules::Rng(0x4444));
    Monster orphan = make_monster(short_fix.data, d2d_row(kHostRaw), sub_centre(26), sub_centre(26), spawn, 0);
    orphan.id = 1;
    orphan.hit_points = 0;
    orphan.mode = "DD";
    orphan.impregnated = true;
    short_fight.monsters.push_back(std::move(orphan));
    short_fight.world(true, 160, 0.04f, crowd);
    assert(short_fight.monsters.size() == 1 && !short_fight.monsters[0].impregnated);

    // Direct level_monster check: passing painworm3 (553) at top=35 must walk from BaseId -> painworm2 (552).
    ImpregnateCase mid{};
    mid.lvl_ex = 34;
    mid.num_mon = 1;
    mid.mon0 = kUnrelated;
    d2d::test::TestData chain_fix;
    build_fixture(chain_fix, mid);
    const Level chain_arena = make_arena(mid);
    const int picked = level_monster(chain_fix.data, chain_arena, d2d_row(553));
    assert(picked == d2d_row(552));
}

}   // namespace

int main() try {
    std::ptrdiff_t checked = 0;
    for (const auto& row : kOracleCases) {
        run_oracle_case(row);
        ++checked;
    }
    test_cast_skill_tracking_and_short_mon_bin();
    std::printf("test_impregnate_death: %td oracle cases + cast tracking/level_monster/short-bin checks passed\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_impregnate_death: %s\n", error.what());
    return 1;
}
