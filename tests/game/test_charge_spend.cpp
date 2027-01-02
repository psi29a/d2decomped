// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A cast from an item's charges spends one (FUN_0056bec0): d2d::game::use_charge against game.exe's own
// run of it, tools/emu/charge_spend.py, on the layer game.exe asked the stat at. And two casts from an item's
// charges: a refused spend doesn't stop the cast, FUN_0056f640 and FUN_0056f7f0 dropping FUN_0056bfe0's answer.

#include <character.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cstdio>
#include <cstdlib>
#include <exception>
#include <vector>

namespace {

struct Case { int skill, level, layer, value, there, found, spent, after; };

#include "../charge_spend_cases.inc"

// Two casts from a charged entry holding `value` (max << 8 | left): false unless both cast, take no mana and
// leave the stat at `first`, then `second`.
bool casts(int value, int first, int second) {
    d2d::test::TestData test;
    auto& bolt = test.skill(36, "Fire Bolt");
    bolt.srvmissile = "firebolt";
    bolt.anim = "SC";
    bolt.mana = 5;
    bolt.manashift = 8;
    test.data.missiles["firebolt"].range = 10;
    d2d::game::World world(&test.data, -1, -1);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    d2d::game::Level open;
    open.ds1 = d2d::ds1::Map(9, 9, 1, 1);
    open.walk.assign(40 * 40, 0);
    fight.enter(&open);
    actor.player.x = actor.player.y = 4.f;
    auto& wand = actor.character.items.emplace_back();
    wand.id = 7;
    wand.location = d2d::d2s::item_location::kEquipped;
    wand.slot = d2d::d2s::body_location::kRightArm;
    wand.identified = true;
    wand.props.push_back({ .stat = d2d::d2s::kChargedSkill, .param = 36 << 6 | 1, .value = value });
    const auto mana = actor.character.stats.values[d2d::d2s::kMana];
    for (const int after : { first, second }) {
        const auto entries = d2d::game::charged_skills(actor.character.items);
        if (entries.size() != 1) return false;
        actor.item_charge = entries.front();
        actor.pmode = -1;
        const auto flying = fight.pending.size();
        if (!fight.cast_missile(36, 6.f, 4.f, 1000)) return false;
        fight.player_modes(false, actor.pmode_until, 0.f);   // the action frame fires and pays
        if (fight.pending.size() != flying + 1) return false;
        if (actor.character.items[0].props[0].value != after || actor.character.stats.values[d2d::d2s::kMana] != mana) return false;
    }
    return true;
}

}  // namespace

/// Every case of the .inc, then the two casts.
int main() try {
    constexpr int kHolder = 5;
    int count = 0;
    for (const auto& want : kCases) {
        std::vector<d2d::d2s::Item> items(1);
        items[0].id = kHolder;
        // A lookup that finds nothing: the item holds the entry a level up only.
        items[0].props.push_back({ .stat = d2d::d2s::kChargedSkill, .param = want.found ? want.layer : want.layer + 1, .value = want.value });
        const d2d::game::ChargedSkill entry{ want.there ? kHolder : kHolder + 1, want.skill, want.level, want.value & 0xff, want.value >> 8 };
        const bool spent = d2d::game::use_charge(items, entry);
        if (spent != (want.spent == 1) || items[0].props[0].value != want.after) {
            std::fprintf(stderr, "test_charge_spend: skill %d level %d value %d: d2d %d %d, game.exe %d %d\n", want.skill, want.level,
                         want.value, int(spent), items[0].props[0].value, want.spent, want.after);
            return EXIT_FAILURE;
        }
        ++count;
    }
    // A max of 3 spends a charge a cast; a max of 0 with one left casts again and again.
    if (!casts(3 << 8 | 3, 3 << 8 | 2, 3 << 8 | 1) || !casts(1, 1, 1)) {
        std::fprintf(stderr, "test_charge_spend: a cast from an item's charges\n");
        return EXIT_FAILURE;
    }
    std::printf("charge spend: %d cases match game.exe\n", count);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_charge_spend: %s\n", error.what());
    return 1;
}
