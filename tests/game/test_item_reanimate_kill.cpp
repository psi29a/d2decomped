// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Item reanimate on kill (stat 155, item event 31: FUN_005c09e0): differential
// check of Fight::reanimate_roll against frozen Game.exe outcomes from
// tools/emu/item_reanimate_kill.py --inc (player and merc kills, boss mask 0xc
// including superuniques, summed duplicate params, killer seed progression, and
// non-killer gear/seed isolation).

#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <uniques.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

namespace {

struct PropSpec {
    int param = 0;
    int value = 0;
};

struct Case {
    const char* name = "";
    int merc_blow = 0;
    int boss = 0;
    int player_id = 0;
    std::uint32_t seed_lo = 0;
    std::uint32_t seed_hi = 0;
    std::vector<PropSpec> props;
    int expected_row = -1;
    int expected_for = -1;
    std::uint32_t expected_seed_lo = 0;
    std::uint32_t expected_seed_hi = 0;
};

auto boss_from_code(int code) -> d2d::rules::Boss {
    switch (code) {
    case 1: return d2d::rules::Boss::champion;
    case 2: return d2d::rules::Boss::unique;
    case 3: return d2d::rules::Boss::superunique;
    case 4: return d2d::rules::Boss::minion;
    case 0:
    default: return d2d::rules::Boss::none;
    }
}

void run_case(const Case& test_case) {
    d2d::game::GameData data;
    d2d::game::Fight::Hero hero;
    hero.id = test_case.player_id;
    hero.merc.emplace();
    hero.merc->id = 200;

    // Seed the killer with the case's exact (lo, hi) and give the bystander a sentinel
    // seed + 100% decoy reanimate item to prove only the killer's gear and seed are read.
    constexpr std::uint32_t kDecoyLo = 0x13572468u;
    constexpr std::uint32_t kDecoyHi = 0x24681357u;
    if (test_case.merc_blow != 0) {
        hero.merc->seed.low = test_case.seed_lo;
        hero.merc->seed.high = test_case.seed_hi;
        hero.seed.low = kDecoyLo;
        hero.seed.high = kDecoyHi;
    } else {
        hero.seed.low = test_case.seed_lo;
        hero.seed.high = test_case.seed_hi;
        hero.merc->seed.low = kDecoyLo;
        hero.merc->seed.high = kDecoyHi;
    }

    auto& killer_items = test_case.merc_blow != 0 ? hero.character.merc_items : hero.character.items;
    auto& decoy_items = test_case.merc_blow != 0 ? hero.character.items : hero.character.merc_items;

    // Place each prop on its own equipped slot so duplicate-param summing across multiple items is exercised.
    int slot = d2d::d2s::body_location::kHead;
    for (const auto& prop : test_case.props) {
        d2d::d2s::Item item;
        item.location = d2d::d2s::item_location::kEquipped;
        item.slot = slot++;
        item.identified = true;
        item.props.push_back({ d2d::d2s::kReanimate, prop.param, prop.value });
        killer_items.push_back(std::move(item));
    }
    {
        d2d::d2s::Item decoy;
        decoy.location = d2d::d2s::item_location::kEquipped;
        decoy.slot = d2d::d2s::body_location::kHead;
        decoy.identified = true;
        decoy.props.push_back({ d2d::d2s::kReanimate, 99, 100 });
        decoy_items.push_back(std::move(decoy));
    }

    d2d::game::World world(&data, -1, -1);
    auto& fight = world.fight;
    fight.actor = &hero;
    fight.heroes = { &hero };
    fight.merc_blow = test_case.merc_blow != 0;

    d2d::game::Monster victim;
    victim.boss = boss_from_code(test_case.boss);
    fight.reanimate_roll(victim);

    const auto& killer_seed = test_case.merc_blow != 0 ? hero.merc->seed : hero.seed;
    const auto& decoy_seed = test_case.merc_blow != 0 ? hero.seed : hero.merc->seed;
    if (victim.reanimate_row != test_case.expected_row || victim.reanimate_for != test_case.expected_for
        || killer_seed.low != test_case.expected_seed_lo || killer_seed.high != test_case.expected_seed_hi
        || decoy_seed.low != kDecoyLo || decoy_seed.high != kDecoyHi) {
        std::fprintf(stderr,
                     "FAIL %s: got row=%d for=%d seed=(%uu,%uu) decoy=(%uu,%uu), "
                     "expected row=%d for=%d seed=(%uu,%uu)\n",
                     test_case.name, victim.reanimate_row, victim.reanimate_for, killer_seed.low, killer_seed.high,
                     decoy_seed.low, decoy_seed.high, test_case.expected_row, test_case.expected_for,
                     test_case.expected_seed_lo, test_case.expected_seed_hi);
        assert(false);
    }
}

void check_merc_blow_without_merc() {
    d2d::game::GameData data;
    d2d::game::Fight::Hero hero;
    hero.id = 42;
    d2d::d2s::Item item;
    item.location = d2d::d2s::item_location::kEquipped;
    item.slot = d2d::d2s::body_location::kRightArm;
    item.identified = true;
    item.props.push_back({ d2d::d2s::kReanimate, 5, 100 });
    hero.character.merc_items.push_back(std::move(item));

    d2d::game::World world(&data, -1, -1);
    auto& fight = world.fight;
    fight.actor = &hero;
    fight.heroes = { &hero };
    fight.merc_blow = true;

    d2d::game::Monster victim;
    victim.boss = d2d::rules::Boss::none;
    fight.reanimate_roll(victim);
    assert(victim.reanimate_row == -1 && victim.reanimate_for == -1);
}

void check_killed_merc_blow_path() {
    d2d::game::GameData data;
    d2d::game::Fight::Hero hero;
    hero.id = 42;
    hero.merc.emplace();
    hero.merc->id = 200;
    hero.merc->seed.low = 1u;
    hero.merc->seed.high = 666u;

    d2d::d2s::Item weapon;
    weapon.location = d2d::d2s::item_location::kEquipped;
    weapon.slot = d2d::d2s::body_location::kRightArm;
    weapon.identified = true;
    weapon.props.push_back({ d2d::d2s::kReanimate, 5, 100 });
    hero.character.merc_items.push_back(std::move(weapon));

    d2d::game::World world(&data, -1, -1);
    auto& fight = world.fight;
    fight.actor = &hero;
    fight.heroes = { &hero };
    fight.merc_blow = true;

    auto& victim = fight.monsters.emplace_back();
    victim.boss = d2d::rules::Boss::none;
    victim.no_exp = true;
    victim.no_drop = true;

    fight.killed(0, 1000, true);
    assert(fight.monsters[0].reanimate_row == 5 && fight.monsters[0].reanimate_for == 42);
}

}  // namespace

int main() try {
    const std::vector<Case> cases = {
#include "item_reanimate_kill_cases.inc"
    };
    assert(!cases.empty());
    for (const auto& test_case : cases) run_case(test_case);
    check_merc_blow_without_merc();
    check_killed_merc_blow_path();
    std::printf("OK: %zu Game.exe FUN_005c09e0 reanimate cases matched Fight::reanimate_roll\n", cases.size());
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
