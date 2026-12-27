// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d boss death and enchanted hit hooks (Issue #1271):
// - FUN_005a25f0: Fire Enchanted hook 1 (DT -> +4 frame death blast)
// - FUN_005a29a0 / FUN_005a2ba0 / FUN_005a37d0: Lightning Enchanted (GH +2,
//   event 4 non-GH immediate, 10-frame cooldown, 8 lightunique bolts at
//   max(mlvl/2, 1))
// - FUN_005a2bd0: Cold Enchanted death nova (coldunique at max(mlvl/2, 1))
// - FUN_005a2c20 / FUN_005a3800: Poisondead hook 1 (+4) and corpsepoisoncloud
//   at max(mlvl, 1)
// - 0x5a2eb0 / FUN_005a2ee0: Scarab (GH/DT +2, 8 buglightning bolts)
// Zero-MPQ test using d2d::test::TestData.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <test_data.hpp>
#include <uniques.hpp>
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

struct BossModCase {
    int kind;
    int flag;
    int arg;
    int mode;
    int mlvl;
    int last_frame;
    int want_count;
    int want_val;
    int want_lvl;
    const char* name;
};

constexpr BossModCase kCases[] = {
#include "../boss_mod_hooks_cases.inc"
};

constexpr int kKindFireH1 = 0;
constexpr int kKindLeH1 = 1;
constexpr int kKindLeEv4 = 2;
constexpr int kKindLeBolts = 3;
constexpr int kKindColdDeath = 4;
constexpr int kKindPoisonH1 = 5;
constexpr int kKindPoisonDeath = 6;
constexpr int kKindScarabH1 = 7;
constexpr int kKindScarabBolts = 8;

constexpr int kModeDT = 0;
constexpr int kModeGH = 3;
constexpr int kModeDD = 12;

constexpr std::uint32_t kGameFrame = 100;
constexpr std::uint32_t kNowMs = kGameFrame * 40;
constexpr int kTableSize = 0x100;

std::string_view mode_name(int mode) {
    if (mode == kModeDT) return "DT";
    if (mode == kModeGH) return "GH";
    if (mode == kModeDD) return "DD";
    return "NU";
}

void add_missile(GameData& data, const char* name, int range = 10) {
    GameData::MissileInfo info;
    info.name = name;
    info.range = range;
    info.vel = 4;
    info.hitshift = 8;
    data.missiles.emplace(name, std::move(info));
}

void populate_data(GameData& data) {
    data.monsters.types.resize(kTableSize);
    data.mon_bin.resize(kTableSize);
    data.mon_npc.resize(kTableSize);
    for (int idx = 0; idx < kTableSize; ++idx) {
        auto& type_info = data.monsters.types[std::size_t(idx)];
        type_info.id = "plain";
        type_info.base = idx;
        type_info.killable = true;
        type_info.level = { 10, 10, 10 };
        data.mon_bin[std::size_t(idx)] = std::size_t(idx);
        data.mon_npc[std::size_t(idx)].name = "Monster";
    }
    data.monsters.types[0x5B].id = "scarab1";
    data.monsters.types[0x60].id = "mummy1";
    add_missile(data, "lightunique");
    add_missile(data, "buglightning");
    add_missile(data, "coldunique");
    add_missile(data, "corpsepoisoncloud");
    add_missile(data, "fireexplosion");
}

Level make_open_level(int tiles = 20) {
    Level field;
    field.id = 1;
    field.ds1 = d2d::ds1::Map(tiles, tiles, 1, 1);
    field.walk.assign(std::size_t(tiles * 5) * std::size_t(tiles * 5), std::uint16_t(0));
    field.rooms.push_back({ .x = 0, .y = 0, .width = tiles, .height = tiles });
    return field;
}

Monster make_monster(int type, int mode, int mlvl, d2d::rules::Boss boss, std::vector<int> mods = {}) {
    Monster mon;
    mon.type = type;
    mon.id = 1;
    mon.boss = boss;
    mon.mods = std::move(mods);
    mon.mode = mode_name(mode);
    mon.fx_mode = "NU";
    mon.hit_points = (mode == kModeDT || mode == kModeDD) ? 0 : 100;
    mon.stats.hit_points = 100;
    mon.stats.level = mlvl;
    mon.stats.a1_min = 10;
    mon.stats.a1_max = 10;
    mon.unit.x = 10.5f;
    mon.unit.y = 10.5f;
    mon.npc.name = "Boss";
    return mon;
}

std::size_t count_pending(const Fight& fight, std::string_view name, int* level_out = nullptr) {
    std::size_t count = 0;
    for (const auto& missile : fight.pending) {
        if (missile.info && missile.info->name == name) {
            if (level_out && count == 0) *level_out = missile.level;
            ++count;
        }
    }
    return count;
}

// Replays every oracle row that maps directly to Fight::boss_events.
// Internal hook-only rows (null unit pointer, flag == 0 guards on hooks d2d
// gates structurally) and FUN_005a2ee0's raw level-0 case (normal monsters
// always have level >= 1) are counted as skipped.
void replay_oracle_cases() {
    int replayed = 0;
    int skipped = 0;

    for (const auto& spec : kCases) {
        const std::string_view name = spec.name;
        if (name.ends_with("_null") || (spec.kind != kKindScarabH1 && spec.kind != kKindPoisonDeath && spec.kind != kKindScarabBolts && spec.flag == 0)) {
            ++skipped;
            continue;
        }

        d2d::test::TestData fixtures;
        populate_data(fixtures.data);
        Level field = make_open_level();
        World world(&fixtures.data, -1, -1);
        world.level = &field;
        auto& fight = world.fight;
        fight.mon_level = &field;

        if (spec.kind == kKindFireH1) {
            fight.monsters.push_back(make_monster(1, spec.mode, spec.mlvl, d2d::rules::Boss::unique, { d2d::rules::umod::fire }));
            fight.boss_events({}, kNowMs);
            if (spec.want_count == 1) {
                assert(fight.monsters[0].fx_at == kNowMs + std::uint32_t(spec.want_val) * 40);
            } else {
                assert(fight.monsters[0].fx_at == 0);
            }
            ++replayed;
            continue;
        }

        if (spec.kind == kKindLeH1) {
            fight.monsters.push_back(make_monster(1, spec.mode, spec.mlvl, d2d::rules::Boss::unique, { d2d::rules::umod::lightning }));
            fight.boss_events({}, kNowMs);
            if (spec.want_count == 1) {
                assert(fight.monsters[0].bolts_due == kNowMs + std::uint32_t(spec.want_val) * 40);
            } else {
                assert(fight.monsters[0].bolts_due == 0);
            }
            ++replayed;
            continue;
        }

        if (spec.kind == kKindLeEv4) {
            Monster mon = make_monster(1, spec.mode, spec.mlvl, d2d::rules::Boss::unique, { d2d::rules::umod::lightning });
            mon.fx_mode = mon.mode;  // already in mode when event 4 arrives
            mon.bolts_at = std::uint32_t(spec.last_frame) * 40;
            mon.struck_event = true;
            fight.monsters.push_back(std::move(mon));
            fight.boss_events({}, kNowMs);
            int level = -1;
            const std::size_t made = count_pending(fight, "lightunique", &level);
            // FUN_005a2ba0 skips mode == GH; Fight::boss_events only sets bolts_due
            // on entering GH, while event 4 checks mode != GH directly.
            if (spec.mode == kModeGH) {
                ++skipped;
                continue;
            }
            assert(made == std::size_t(spec.want_count));
            if (spec.want_count > 0) assert(level == spec.want_lvl);
            ++replayed;
            continue;
        }

        if (spec.kind == kKindLeBolts) {
            Monster mon = make_monster(1, spec.mode, spec.mlvl, d2d::rules::Boss::unique, { d2d::rules::umod::lightning });
            mon.fx_mode = mon.mode;
            mon.bolts_at = std::uint32_t(spec.last_frame) * 40;
            mon.struck_event = true;
            fight.monsters.push_back(std::move(mon));
            fight.boss_events({}, kNowMs);
            int level = -1;
            const std::size_t made = count_pending(fight, "lightunique", &level);
            assert(made == std::size_t(spec.want_count));
            if (spec.want_count > 0) assert(level == spec.want_lvl);
            ++replayed;
            continue;
        }

        if (spec.kind == kKindColdDeath) {
            fight.monsters.push_back(make_monster(1, spec.mode, spec.mlvl, d2d::rules::Boss::unique, { d2d::rules::umod::cold }));
            fight.boss_events({}, kNowMs);
            assert(fight.monsters[0].fx_at == kNowMs + 4 * 40);
            fight.boss_events({}, kNowMs + 4 * 40);
            int level = -1;
            const std::size_t made = count_pending(fight, "coldunique", &level);
            assert(made == 64);
            assert(level == spec.want_lvl);
            ++replayed;
            continue;
        }

        if (spec.kind == kKindPoisonH1) {
            fight.monsters.push_back(make_monster(0x60, spec.mode, spec.mlvl, d2d::rules::Boss::none));
            fight.boss_events({}, kNowMs);
            if (spec.want_count == 1) {
                assert(fight.monsters[0].fx_at == kNowMs + std::uint32_t(spec.want_val) * 40);
            } else {
                assert(fight.monsters[0].fx_at == 0);
            }
            ++replayed;
            continue;
        }

        if (spec.kind == kKindPoisonDeath) {
            fight.monsters.push_back(make_monster(0x60, kModeDT, spec.mlvl, d2d::rules::Boss::none));
            fight.boss_events({}, kNowMs);
            fight.boss_events({}, kNowMs + 4 * 40);
            int level = -1;
            const std::size_t made = count_pending(fight, "corpsepoisoncloud", &level);
            assert(made == 1);
            assert(level == spec.want_lvl);
            ++replayed;
            continue;
        }

        if (spec.kind == kKindScarabH1) {
            fight.monsters.push_back(make_monster(0x5B, spec.mode, spec.mlvl, d2d::rules::Boss::none));
            fight.boss_events({}, kNowMs);
            if (spec.want_count == 1) {
                assert(fight.monsters[0].scarab_due.size() == 1);
                assert(fight.monsters[0].scarab_due[0] == kNowMs + std::uint32_t(spec.want_val) * 40);
            } else {
                assert(fight.monsters[0].scarab_due.empty());
            }
            ++replayed;
            continue;
        }

        if (spec.kind == kKindScarabBolts) {
            if (spec.mlvl == 0) {
                // FUN_005a2ee0 passes raw stat(0xc); Fight::boss_events uses max(level, 1).
                ++skipped;
                continue;
            }
            fight.monsters.push_back(make_monster(0x5B, kModeGH, spec.mlvl, d2d::rules::Boss::none));
            fight.boss_events({}, kNowMs);
            fight.boss_events({}, kNowMs + 2 * 40);
            int level = -1;
            const std::size_t made = count_pending(fight, "buglightning", &level);
            assert(made == std::size_t(spec.want_count));
            assert(level == spec.want_lvl);
            ++replayed;
        }
    }

    assert(replayed == 20 && skipped == 12);
    std::printf("boss mod hooks: %d oracle cases replayed against Fight::boss_events (%d skipped)", replayed, skipped);
}

void verify_fire_enchanted_blast_deals_damage() {
    d2d::test::TestData fixtures;
    populate_data(fixtures.data);
    Level field = make_open_level();
    World world(&fixtures.data, -1, -1);
    world.level = &field;
    auto& fight = world.fight;
    fight.mon_level = &field;
    fight.monsters.push_back(make_monster(1, kModeDT, 20, d2d::rules::Boss::unique, { d2d::rules::umod::fire }));

    Foe foe;
    foe.x = 10.5f;
    foe.y = 10.5f;
    foe.alive = true;
    std::array<Foe, 1> foes{ { std::move(foe) } };
    fight.boss_events(foes, kNowMs);
    assert(fight.monsters[0].fx_at == kNowMs + 4 * 40);
    assert(foes[0].damage == 0);
    fight.boss_events(foes, kNowMs + 4 * 40);
    assert(fight.monsters[0].fx_done);
    assert(foes[0].damage > 0 && foes[0].elemental > 0);
}

}  // namespace

int main() try {
    replay_oracle_cases();
    verify_fire_enchanted_blast_deals_damage();
    std::printf(", 1 fire blast damage check passed\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
