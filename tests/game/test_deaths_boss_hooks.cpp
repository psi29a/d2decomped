// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d deaths.cpp fidelity regression test:
// - Fight::boss_events killself (FUN_005a3aa0 -> FUN_005541b0): mode-only
//   liveness checked BEFORE state 0x36 (uninterruptable)
// - Fight::boss_events suicideminion (FUN_005a3e70): !gone && GH kills to DT
//   and queues +4 blast; DT/DD queues +4 blast; NU does nothing even at 0 HP
// - Fight::boss_events partydead (FUN_005a2cc0): mode-only liveness kills
//   siblings even at sub-point HP
// - Fight::boss_events family_mods (FUN_005b21b0): bounds-checked monster.type
//   and BaseId translated through mon_bin (including shifted Expansion offset)
// - Fight::boss_events Lightning Enchanted / 4-frame death blast: mode-only
//   liveness and !gone guard
// - Fight::quest_death (FUN_005dfbf0): empty-mon_bin fallback
// - Fight::kill_events is_demon (FUN_0063e940): bounds-checked monster.type
// - Fight::suicide_blast / Fight::pet_strike: OOB monster.type safety
// Zero-MPQ regression test using d2d::test::TestData.

#include <ai/units.hpp>
#include <character.hpp>
#include <combat.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <item_events.hpp>
#include <level.hpp>
#include <missiles.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <uniques.hpp>
#include <world.hpp>

#include <algorithm>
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

struct DeathsOracleCase {
    int kind;
    int cls;
    int mode;
    int hp;
    int gone;
    int uninterruptable;
    int want_ret;
    const char* name;
};

constexpr DeathsOracleCase kCases[] = {
#include "../deaths_boss_hooks_cases.inc"
};

constexpr int kKindKillself = 0;
constexpr int kKindSuicide = 1;
constexpr int kKindPartydead = 2;
constexpr int kKindFamily = 3;
constexpr int kKindDemon = 4;

constexpr int kModeDT = 0;
constexpr int kModeGH = 3;
constexpr int kModeDD = 12;

constexpr int kTableSize = 0x220;
constexpr int kDimVisionSkill = 71;
constexpr std::uint32_t kNowMs = 1000;

std::string_view mode_name(int mode) {
    if (mode == kModeDT) return "DT";
    if (mode == kModeGH) return "GH";
    if (mode == kModeDD) return "DD";
    return "NU";
}

float subtile_centre(int subtile) {
    return (float(subtile) + 0.5f) / 5.0f;
}

d2d::rules::MonType make_mon_type(const char* id, int base_row, bool demon = false) {
    d2d::rules::MonType type_info;
    type_info.id = id;
    type_info.base = base_row;
    type_info.level = { 10, 10, 10 };
    type_info.killable = true;
    type_info.corpse_sel = true;
    type_info.velocity = 6;
    type_info.demon = demon;
    for (auto& diff : type_info.diff) {
        diff.min_hp = diff.max_hp = 100;
        diff.aip[0] = 2;
        diff.aip[3] = 4;
        diff.aip[7] = 100;
    }
    return type_info;
}

void add_missile(GameData& data, const char* name, int range = 10) {
    GameData::MissileInfo info;
    info.name = name;
    info.range = range;
    info.vel = 0;
    info.hitshift = 8;
    data.missiles.emplace(name, std::move(info));
}

Level make_open_level(int tiles = 24) {
    Level field;
    field.id = 1;
    field.ds1 = d2d::ds1::Map(tiles, tiles, 1, 1);
    field.walk.assign(std::size_t(tiles * 5) * std::size_t(tiles * 5), std::uint16_t(0));
    field.rooms.push_back({ .x = 0, .y = 0, .width = tiles, .height = tiles });
    return field;
}

void populate_identity_data(GameData& data) {
    data.monsters.types.resize(kTableSize);
    data.mon_npc.resize(kTableSize);
    data.mon_bin.resize(kTableSize);
    for (int idx = 0; idx < kTableSize; ++idx) {
        data.monsters.types[std::size_t(idx)] = make_mon_type("plain", idx);
        data.mon_bin[std::size_t(idx)] = std::size_t(idx);
        data.mon_npc[std::size_t(idx)].name = "Monster";
    }
    data.monsters.types[0x5B] = make_mon_type("scarab1", 0x5B);
    data.monsters.types[0x5C] = make_mon_type("scarab2", 0x5B);
    data.monsters.types[0x60] = make_mon_type("mummy1", 0x60);
    data.monsters.types[0x154] = make_mon_type("boneprison1", 0x154);
    data.monsters.types[0x1B4] = make_mon_type("reanimatedhorde1", 0x1B4);
    data.monsters.types[0x1B5] = make_mon_type("reanimatedhorde2", 0x1B4);
    data.monsters.types[0x1CD] = make_mon_type("suicideminion1", 0x1CD);
    data.monsters.types[0x1CE] = make_mon_type("suicideminion2", 0x1CD);
    data.monsters.types[0x1F5] = make_mon_type("frozenhorror1", 0x1F5);
    data.monsters.types[0x1F6] = make_mon_type("frozenhorror2", 0x1F5);
    data.monsters.types[0x21C] = make_mon_type("ancientbarb1", 0x21C);
    data.monsters.types[0x10] = make_mon_type("bad_base_neg", -1);
    data.monsters.types[0x11] = make_mon_type("bad_base_oob", 999);
    data.monsters.types[0x20] = make_mon_type("demon_mon", 0x20, true);
    data.monsters.types[0x21] = make_mon_type("plain_mon", 0x21, false);
    data.monsters.lvl.resize(12);
    for (auto& row : data.monsters.lvl) {
        row.hit_points = { 50, 50, 50 };
        row.damage = { 10, 10, 10 };
    }
    add_missile(data, "suicideiceexplode");
    add_missile(data, "suicidecorpseexplode");
    add_missile(data, "corpsepoisoncloud");
    add_missile(data, "monstercorpseexplode");
    add_missile(data, "fireexplosion");
}

Monster make_monster_fixture(int type, int mode, int hit_points, int gone, int id = 1) {
    Monster mon;
    mon.type = type;
    mon.id = id;
    mon.align = 0;
    mon.hit_points = hit_points;
    mon.life_frac = hit_points == 0 ? 128 : 0;
    mon.stats.hit_points = 100;
    mon.stats.level = 10;
    mon.stats.a1_min = 10;
    mon.stats.a1_max = 10;
    mon.mode = mode_name(mode);
    mon.fx_mode = mon.mode;
    mon.gone = gone != 0;
    mon.unit.x = subtile_centre(20);
    mon.unit.y = subtile_centre(20);
    mon.npc.name = "Fixture";
    return mon;
}

void setup_demon_kill_hero(GameData& data, Character& character) {
    data.rules.item_info.emplace("amu", d2d::rules::ItemInfo{ .type = "amul" });
    d2d::d2s::Item amulet;
    amulet.code = "amu";
    amulet.id = 1;
    amulet.identified = true;
    amulet.location = d2d::d2s::item_location::kEquipped;
    amulet.slot = d2d::d2s::body_location::kNeck;
    amulet.props.push_back(d2d::d2s::ItemProp{
        .stat = d2d::rules::kStatHealAfterDemonKill,
        .value = 7,
    });
    character.character_class = d2d::d2s::kNecromancer;
    character.name = "Tester";
    character.stats.values[d2d::d2s::kStr] = 20;
    character.stats.values[d2d::d2s::kDex] = 20;
    character.stats.values[d2d::d2s::kLevel] = 10;
    character.stats.values[d2d::d2s::kMaxLife] = 100 * 256;
    character.stats.values[d2d::d2s::kLife] = 20 * 256;
    character.items.push_back(std::move(amulet));
    character.panel = panel_stats(data, character.header, character.items, character.stats);
}

int replay_oracle_case(const DeathsOracleCase& spec) {
    d2d::test::TestData fixtures;
    populate_identity_data(fixtures.data);
    Level field = make_open_level();
    World world(&fixtures.data, -1, -1);
    world.level = &field;
    auto& fight = world.fight;
    fight.mon_level = &field;

    if (spec.kind == kKindKillself) {
        Monster target = make_monster_fixture(spec.cls, spec.mode, spec.hp, spec.gone, 10);
        target.killself_at = kNowMs;
        target.whirl = spec.uninterruptable != 0;
        fight.monsters.push_back(std::move(target));
        fight.boss_events({}, kNowMs);
        const auto& after = fight.monsters[0];
        if (!fight.kills.empty()) {
            assert(after.mode == "DT" && after.killself_at == 0);
            return 2;
        }
        if (after.killself_at == kNowMs + 3 * 40) return 1;
        assert(after.killself_at == 0);
        return 0;
    }

    if (spec.kind == kKindSuicide) {
        Monster target = make_monster_fixture(spec.cls, spec.mode, spec.hp, spec.gone, 11);
        fight.monsters.push_back(std::move(target));
        fight.boss_events({}, kNowMs);
        const auto& after = fight.monsters[0];
        if (after.fx_at == kNowMs + 4 * 40) {
            return spec.mode == kModeGH && after.mode == "DT" ? 2 : 1;
        }
        assert(after.fx_at == 0);
        return 0;
    }

    if (spec.kind == kKindPartydead) {
        Monster dying = make_monster_fixture(spec.cls, kModeDT, 0, 0, 101);
        dying.fx_mode = "NU";
        dying.party_owner = 100;
        Monster sibling = make_monster_fixture(spec.cls, spec.mode, spec.hp, spec.gone, 102);
        sibling.party_owner = 100;
        sibling.breath = 7;
        fight.monsters.push_back(std::move(dying));
        fight.monsters.push_back(std::move(sibling));
        fight.boss_events({}, kNowMs);
        return fight.monsters[1].mode == "DT" && fight.monsters[1].breath == -1 ? 1 : 0;
    }

    if (spec.kind == kKindFamily) {
        Monster mon = make_monster_fixture(spec.cls, kModeDT, 0, 0, 200);
        mon.fx_mode = "NU";
        mon.unit.facing.now = 0;
        mon.unit.dir = 0;
        if (spec.cls == 0x5B || spec.cls == 0x5C) {
            mon.mode = "GH";
            mon.hit_points = 50;
        } else if (spec.cls == 0x1CD || spec.cls == 0x1CE) {
            mon.mode = "GH";
            mon.hit_points = 50;
        } else if (spec.cls == 0x1B4 || spec.cls == 0x1B5) {
            mon.mode = "DD";
            mon.fx_mode = "DD";
            mon.rise_at = kNowMs;
        } else if (spec.cls == 0x154) {
            mon.party_owner = 100;
            Monster sib = make_monster_fixture(0x21, 1, 50, 0, 201);
            sib.party_owner = 100;
            fight.monsters.push_back(std::move(sib));
        }
        fight.monsters.insert(fight.monsters.begin(), std::move(mon));
        fight.boss_events({}, kNowMs);
        const auto& after = fight.monsters[0];
        if (!after.scarab_due.empty()) return d2d::rules::umod::scarab;
        if (after.shatter) return d2d::rules::umod::shatter;
        if (after.mode == "S1") return d2d::rules::umod::ai_after_death;
        if (spec.cls == 0x154 && fight.monsters.size() > 1 && fight.monsters[1].mode == "DT") {
            return d2d::rules::umod::partydead;
        }
        if ((spec.cls == 0x1CD || spec.cls == 0x1CE) && after.mode == "DT") {
            return d2d::rules::umod::suicideminion;
        }
        if (after.fx_at == kNowMs + 4 * 40) return d2d::rules::umod::poisondead;
        if (after.unit.facing.now != 0) return d2d::rules::umod::questcomplete;
        return 0;
    }

    assert(spec.kind == kKindDemon);
    Character character;
    setup_demon_kill_hero(fixtures.data, character);
    world.enter(character);
    world.level = &field;
    fight.enter(&field);
    Monster victim = make_monster_fixture(spec.cls, kModeDT, 0, 0, 300);
    fight.monsters.push_back(std::move(victim));
    const std::int64_t before = world.actor->character.stats.values[d2d::d2s::kLife];
    fight.killed(0, kNowMs, true, Fight::KillRecord::weapon);
    const std::int64_t after = world.actor->character.stats.values[d2d::d2s::kLife];
    return after > before ? 1 : 0;
}

void check_shifted_mon_bin() {
    d2d::test::TestData fixtures;
    auto& data = fixtures.data;
    constexpr int kShiftedRows = kTableSize + 1;
    data.monsters.types.resize(kShiftedRows);
    data.mon_npc.resize(kShiftedRows);
    data.mon_bin.resize(kTableSize);
    for (int idx = 0; idx < kShiftedRows; ++idx) {
        data.monsters.types[std::size_t(idx)] = make_mon_type("plain", idx);
        data.mon_npc[std::size_t(idx)].name = "Shifted";
    }
    for (int bin_id = 0; bin_id < kTableSize; ++bin_id) {
        data.mon_bin[std::size_t(bin_id)] = std::size_t(bin_id < 0x19A ? bin_id : bin_id + 1);
    }
    data.monsters.types[0x1B4] = make_mon_type("barricadetower", 0x1B4);
    data.monsters.types[0x1B5] = make_mon_type("reanimatedhorde1", 0x1B5);
    data.monsters.types[0x1CE] = make_mon_type("suicideminion1", 0x1CE);
    data.monsters.types[0x1F6] = make_mon_type("frozenhorror1", 0x1F6);

    Level field = make_open_level();
    World world(&data, -1, -1);
    world.level = &field;
    auto& fight = world.fight;
    fight.mon_level = &field;

    Monster tower = make_monster_fixture(0x1B4, kModeDD, 0, 0, 1);
    tower.fx_mode = "DD";
    tower.rise_at = kNowMs;
    tower.unit.x = subtile_centre(20);
    Monster horde = make_monster_fixture(0x1B5, kModeDD, 0, 0, 2);
    horde.fx_mode = "DD";
    horde.rise_at = kNowMs;
    horde.unit.x = subtile_centre(40);
    Monster suicide = make_monster_fixture(0x1CE, kModeGH, 50, 0, 3);
    suicide.unit.x = subtile_centre(60);
    Monster horror = make_monster_fixture(0x1F6, kModeDT, 0, 0, 4);
    horror.fx_mode = "NU";
    horror.unit.x = subtile_centre(80);
    fight.monsters.push_back(std::move(tower));
    fight.monsters.push_back(std::move(horde));
    fight.monsters.push_back(std::move(suicide));
    fight.monsters.push_back(std::move(horror));
    fight.boss_events({}, kNowMs);
    assert(fight.monsters[0].mode == "DD" && fight.monsters[0].rise_at == kNowMs);
    assert(fight.monsters[1].mode == "S1" && fight.monsters[1].ai_state == 1);
    assert(fight.monsters[2].mode == "DT");
    assert(fight.monsters[3].shatter);
}

void check_empty_mon_bin_quest_death() {
    d2d::test::TestData fixtures;
    auto& data = fixtures.data;
    data.mon_bin.clear();
    data.monsters.types.resize(0xA0);
    for (int idx = 0; idx < 0xA0; ++idx) {
        data.monsters.types[std::size_t(idx)] = make_mon_type("plain", idx);
    }
    Level field = make_open_level();
    World world(&data, -1, -1);
    world.level = &field;
    auto& fight = world.fight;
    Monster victim = make_monster_fixture(1, 1, 100, 0, 10);
    victim.unit.x = subtile_centre(22);
    victim.unit.y = subtile_centre(20);
    fight.monsters.push_back(std::move(victim));
    Monster andariel = make_monster_fixture(0x9C, kModeDT, 0, 0, 20);
    fight.quest_death(andariel, kNowMs);
    assert(fight.monsters[0].killself_at > 0);
}

void check_subpoint_and_gone_boss_blast() {
    d2d::test::TestData fixtures;
    populate_identity_data(fixtures.data);
    Level field = make_open_level();
    World world(&fixtures.data, -1, -1);
    world.level = &field;
    auto& fight = world.fight;
    fight.mon_level = &field;

    Monster boss = make_monster_fixture(0x21, 1, 0, 0, 400);
    boss.boss = d2d::rules::Boss::unique;
    boss.mods = { d2d::rules::umod::fire };
    fight.monsters.push_back(std::move(boss));
    fight.boss_events({}, kNowMs);
    assert(fight.monsters[0].fx_at == 0 && fight.pending.empty());

    fight.monsters[0].gone = true;
    fight.boss_events({}, kNowMs + 40);
    assert(fight.monsters[0].fx_at == 0 && fight.pending.empty());

    fight.monsters[0].gone = false;
    fight.monsters[0].mode = "DT";
    fight.boss_events({}, kNowMs + 80);
    assert(fight.monsters[0].fx_at == kNowMs + 80 + 4 * 40);
    fight.boss_events({}, kNowMs + 80 + 4 * 40);
    // The client's look (FUN_004ad1a0): five of each, on it and on its diagonals.
    assert(fight.pending.size() == 10);
    for (const char* const look : { "monstercorpseexplode", "fireexplosion" })
        assert(std::ranges::count_if(fight.pending, [&](const auto& made) { return made.info->name == look && made.visual_only; }) == 5);
}

void check_oob_type_safety() {
    d2d::test::TestData fixtures;
    populate_identity_data(fixtures.data);
    d2d::rules::Skill dim;
    dim.id = kDimVisionSkill;
    dim.auralen.code.push_back({ d2d::rules::Calc::Const, 10 });
    fixtures.data.skills.rows.resize(kDimVisionSkill + 1);
    fixtures.data.skills.rows[kDimVisionSkill] = std::move(dim);

    Character character;
    setup_demon_kill_hero(fixtures.data, character);
    Level field = make_open_level();
    World world(&fixtures.data, -1, -1);
    world.enter(character);
    world.level = &field;
    auto& fight = world.fight;
    fight.enter(&field);

    // Explicit suicideminion mod on OOB monster types (-1 and 999) must not crash.
    for (const int bad_type : { -1, 999 }) {
        fight.monsters.clear();
        Monster bad = make_monster_fixture(bad_type, kModeDT, 0, 0, 500 + bad_type);
        bad.mods = { d2d::rules::umod::suicideminion };
        bad.fx_at = kNowMs;
        fight.monsters.push_back(std::move(bad));
        fight.boss_events({}, kNowMs);
        assert(fight.monsters[0].fx_done);
    }

    // pet_strike with Blood Golem drain + Clay Golem slow against OOB monster types.
    Fight::Hero::Pet pet;
    pet.skill = 0;
    pet.level = 1;
    pet.slow = 25;
    pet.monster.id = 900;
    pet.monster.stats.level = 10;
    pet.monster.stats.hit_points = 100;
    pet.monster.hit_points = 50;
    d2d::rules::Skill golem_skill;
    golem_skill.id = 0;
    golem_skill.aura_event[0] = "domeleedamage";
    golem_skill.aura_event_func[0] = 23;
    fixtures.data.skills.rows[0] = std::move(golem_skill);

    for (const int bad_type : { -1, 999 }) {
        fight.monsters.clear();
        Monster target = make_monster_fixture(bad_type, 1, 100, 0, 600 + bad_type);
        fight.monsters.push_back(std::move(target));
        const d2d::rules::Blow blow{ .hit = true, .damage = 5, .phys_fine = 5 * 256 };
        fight.pet_strike(pet, 0, blow, kNowMs);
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
    check_shifted_mon_bin();
    check_empty_mon_bin_quest_death();
    check_subpoint_and_gone_boss_blast();
    check_oob_type_safety();
    std::printf("deaths boss hooks: %zu oracle cases replayed (0 skipped), 4 behavioral checks passed\n", replayed);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_deaths_boss_hooks: %s\n", error.what());
    return 1;
}
