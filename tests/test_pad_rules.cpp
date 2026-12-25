// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// test-includes: apps/d2d
// A pad's own choices: which foe a skill goes at, what stays in the bag when the rest goes to the stash, the loot list's
// order, and when the pad shakes.
#include "input/gamepad_map.hpp"
#include "input/pad_rumble.hpp"
#include "input/target_rules.hpp"
#include "items/loot_rank.hpp"
#include "items/stow.hpp"

#include <item_text.hpp>
#include <rules.hpp>

#include <array>
#include <cassert>
#include <cstdio>
#include <exception>
#include <vector>

using namespace d2d::client;
using namespace d2d::client::pad;

namespace {

void test_targets() {
    // A boss a few tiles behind its minions is picked over them, unless it can't be hurt.
    const FoeFacts boss{ .boss = true }, champion{ .champion = true };
    assert(foe_bonus(SkillRule::kPlain, boss) > foe_bonus(SkillRule::kPlain, champion));
    assert(foe_bonus(SkillRule::kPlain, champion) > foe_bonus(SkillRule::kPlain, {}));
    assert(foe_bonus(SkillRule::kPlain, { .boss = true, .immune = true }) < 0.f);
    // A crowd counts for a skill that lands on a spot only; a curse goes on to the foes without it.
    assert(foe_bonus(SkillRule::kArea, { .beside = 3 }) > foe_bonus(SkillRule::kArea, {}));
    assert(foe_bonus(SkillRule::kPlain, { .beside = 3 }) == 0.f);
    assert(foe_bonus(SkillRule::kCurse, { .boss = true, .cursed = true }) < 0.f);
    assert(corpse_bonus(3, false) > corpse_bonus(1, false) && corpse_bonus(0, true) > corpse_bonus(5, false));

    Aim aim;
    aim.reach = aim.sticky_reach = kAimReach;
    std::array<Candidate, 2> foes{ Candidate{ 1, 2.f, 0.f }, Candidate{ 2, 5.f, 0.f } };
    assert(pick_target(0, 0, 1, 0, foes, -1, aim) == 0);
    foes[1].bonus = foe_bonus(SkillRule::kPlain, boss);
    assert(pick_target(0, 0, 1, 0, foes, -1, aim) == 1);
    foes[1].x = kAimReach + 1;                         // out of reach is out of reach, boss or not
    assert(pick_target(0, 0, 1, 0, foes, -1, aim) == 0);
}

void test_items() {
    d2d::rules::Tables tables;
    const auto add = [&](const char* code, const char* type, int quest = 0, int level = 1) {
        tables.item_info[code].type = type;
        tables.item_base[code].quest = quest;
        tables.item_base[code].level = level;
    };
    // ItemTypes.txt's parents, as far as these go.
    tables.types["scha"].equiv = { "char", "" };
    tables.types["bowq"].equiv = { "misl", "" };
    add("cap", "helm");
    add("box", "misc", 10);
    add("cm1", "scha");
    add("key", "key");
    add("tbk", "book");
    add("aqv", "bowq");
    add("leg", "club", 4);
    add("r01", "rune", 0, 11);
    add("r33", "rune", 0, 69);
    add("gcv", "gema");
    for (const char* code : { "box", "cm1", "key", "tbk", "aqv", "leg" }) assert(stays_in_bag(tables, code));
    for (const char* code : { "cap", "r01", "gcv" }) assert(!stays_in_bag(tables, code));
    assert(stays_in_bag(tables, "???"));               // unknown: left alone

    // Best first; a white item last but for arrows.
    const std::vector<int> best{ loot_rank(tables, "leg", 2, false), loot_rank(tables, "cap", 7, false), loot_rank(tables, "r33", 8, false),
        loot_rank(tables, "cap", 5, false), loot_rank(tables, "cap", 6, false), loot_rank(tables, "cap", 4, false), loot_rank(tables, "r01", 8, false),
        loot_rank(tables, "gcv", 2, false), loot_rank(tables, "cap", 2, false), loot_rank(tables, "", 2, true), loot_rank(tables, "aqv", 2, false) };
    for (std::size_t place = 1; place < best.size(); ++place) assert(best[place - 1] > best[place]);

    // A local game's view tells a ground item's quality by its label's colour alone.
    using namespace d2d::game;
    assert(shown_quality(text_rgb(kTextGreen)) == 5 && shown_quality(text_rgb(kTextWhite)) == 2 && shown_quality(text_rgb(kTextGrey)) == 2);
    assert(shown_unique(tables, "cap", text_rgb(kTextGold)) && !shown_unique(tables, "cap", text_rgb(kTextYellow)));
    assert(!shown_unique(tables, "leg", text_rgb(kTextGold)));       // gold for a quest item
}

void test_rumble() {
    assert(rumble_scale(0) == 0.f && rumble_scale(2) < rumble_scale(1) && rumble_scale(1) < rumble_scale(3));
    Rumbler rumbler;
    const std::vector<int> none, ring{ 7 }, amulet{ 9 };
    const auto shake = [&](int life, const std::vector<int>& dropped, const std::vector<int>& carried, int who = 0) { return rumbler.step(who, life, 100, dropped, carried); };
    const Shake still = shake(100, none, none);
    assert(still.strength == 0.f);
    // A unique shakes as it drops, once; one the hero put down doesn't.
    const Shake drop = shake(100, ring, none), lies = shake(100, ring, none);
    assert(drop.strength > 0.f && drop.length_ms > Shake{}.length_ms && lies.strength == 0.f);
    const Shake worn = shake(100, none, amulet), put_down = shake(100, amulet, none);
    assert(worn.strength == 0.f && put_down.strength == 0.f);
    // Life running low shakes once, and again only after it has come back up.
    static_cast<void>(shake(32, none, none));
    const Shake low = shake(29, none, none), lower = shake(28, none, none), some = shake(35, none, none), dips = shake(29, none, none);
    assert(low.strength == 1.f && lower.strength == 0.f && some.strength == 0.f && dips.strength < 1.f);
    static_cast<void>(shake(60, none, none));
    const Shake low_again = shake(29, none, none);
    assert(low_again.strength == 1.f);
    // The screen goes to a partner with less life, and back: neither was hit.
    static_cast<void>(shake(100, none, none));
    const Shake partner = shake(20, none, none, 1), partner_hit = shake(10, none, none, 1), back = shake(100, none, none);
    assert(partner.strength == 0.f && partner_hit.strength > 0.f && back.strength == 0.f);
    // A new game's ids start again.
    static_cast<void>(rumbler.step(0, 0, 0, none, none));
    static_cast<void>(shake(100, none, none));
    const Shake next_game = shake(100, ring, none);
    assert(next_game.strength > 0.f);
}

}  // namespace

int main() try {
    test_targets();
    test_items();
    test_rumble();
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pad_rules: %s\n", error.what());
    return 1;
}
