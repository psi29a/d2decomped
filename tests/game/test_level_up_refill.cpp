// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The level-up's refill (FUN_00570880) fills to the maxima at the new level:
// the gear's per-level life (216, op 2) at it, and the items' max life %
// (76) of the grown raw maximum, not the last frame's (Fight::levelled_up).
// Over hand-made tables.
#include <cues.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <loot.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    using namespace d2d::d2s;
    const GameData game_data;
    Level wild;
    const Level* level = &wild;
    d2d::rules::Rng rng{ 1 };
    Cues cues;
    Loot loot{ &game_data, level, rng, cues };
    Fight fight{ &game_data, level, rng, loot, cues };
    Fight::Hero hero;
    fight.act_as(hero);
    auto& helm = hero.character.items.emplace_back();
    helm.code = "cap";
    helm.identified = true;
    helm.location = item_location::kEquipped;
    helm.slot = body_location::kHead;
    helm.props = { { .stat = 216, .value = 8 } };            // hp/lvl 8: a life a level
    auto& values = hero.character.stats.values;
    values[kLevel] = 10;
    hero.item_max[0] = (8 << 8) * 10 >> 3;                   // update_fighters' share at level 10: 10 life
    values[kMaxLife] = values[kLife] = (100 + 10) * 256;
    values[kMaxMana] = values[kMana] = 50 * 256;
    const auto before = hero.character.stats;
    // rules::gain_exp's level-up: 2 life and mana, refilled to the old maxima.
    values[kLevel] = 11;
    values[kMaxLife] = values[kLife] = 112 * 256;
    values[kMaxMana] = 52 * 256;
    values[kMana] = 10 * 256;
    fight.levelled_up(before, 0);
    assert(hero.character.panel.per_level_max[0] == (8 << 8) * 11 >> 3);
    assert(values[kMaxLife] == 113 * 256 && values[kLife] == 113 * 256);   // the level's life share in, and full
    assert(hero.item_max[0] == 11 * 256);                                   // so the next frame adds nothing more
    assert(values[kMaxMana] == 52 * 256 && values[kMana] == 52 * 256);
    // Dead, the life stays 0; mana and stamina still fill.
    values[kLife] = 0;
    values[kMana] = 0;
    const auto dead = hero.character.stats;
    values[kLevel] = 12;
    fight.levelled_up(dead, 0);
    assert(values[kMaxLife] == 114 * 256 && values[kLife] == 0 && values[kMana] == values[kMaxMana]);
    // The items' max life % (76) of the raw maximum: 50 % of 100 own life, then of 102.
    helm.props = { { .stat = 76, .value = 50 } };
    values[kLevel] = 10;
    hero.item_max[0] = 50 * 256;
    values[kMaxLife] = values[kLife] = 150 * 256;
    const auto percent = hero.character.stats;
    values[kLevel] = 11;
    values[kMaxLife] = values[kLife] = 152 * 256;             // rules::gain_exp's 2 life, refilled
    fight.levelled_up(percent, 0);
    assert(values[kMaxLife] == 153 * 256 && values[kLife] == 153 * 256 && hero.item_max[0] == 51 * 256);
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_level_up_refill: %s\n", error.what());
    return 1;
}
