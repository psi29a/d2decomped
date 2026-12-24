// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The shapes' blows on made-up rows (tools/emu/rabies_rolls.py). Rabies' start (FUN_005c79e0) rolls to hit and on a miss
// doesn't start: no mana, no swing. A started one always infects at the action frame (FUN_005c7c20), its bite missing or
// not, for 10 frames at least. Feral Rage (FUN_005c7690) makes its whole blow as it starts.

#include "../test_data.hpp"

#include <ai/units.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::game;
using d2d::rules::ServerDoFunction;
using d2d::rules::ServerStartFunction;

namespace {
constexpr int kRabies = 1, kFeralRage = 2;
constexpr std::int64_t kMana = 100 << 8;

struct Rig {
    d2d::test::TestData made;
    Level field;
    World world{ &made.data, 5, 5 };
    Fight& fight = world.fight;
    World::Player& actor = *world.actor;
    Rig() {
        made.monster(0, "fallen");
        made.skill(0, "Attack").srvdofunc = ServerDoFunction::kAttack;
        auto& rabies = made.skill(kRabies, "Rabies");
        rabies.srvstfunc = ServerStartFunction::kRabies;
        rabies.srvdofunc = ServerDoFunction::kRabies;
        rabies.mana = 10; rabies.manashift = 8;
        rabies.etype = 3; rabies.elen = 4;
        rabies.emin = rabies.emax = 512;
        auto& feral = made.skill(kFeralRage, "Feral Rage");
        feral.srvstfunc = ServerStartFunction::kStackingStrike;
        feral.srvdofunc = ServerDoFunction::kStackingStrike;
        feral.mana = 3; feral.manashift = 8; feral.srcdam = 128;
        field.id = d2d::rules::level_ids::kBloodMoor;
        field.ds1 = d2d::ds1::Map(16, 16, 1, 1);
        field.walk.assign(80 * 80, 0);
        world.level = &field;
        fight.enter(&field);
        fight.skill_level = [](int) { return 1; };
        fight.skill_base = fight.skill_level;
        fight.monsters.clear();
        auto& monster = fight.monsters.emplace_back();
        monster.type = 0; monster.id = 90;
        monster.unit.x = 4.5f; monster.unit.y = 4.1f;
        monster.hit_points = monster.stats.hit_points = 100000;
        monster.set_life_fine(100000 << 8);
        actor.player.x = actor.player.y = 4.1f;
        actor.character.stats.values[d2d::d2s::kLife] = 100 << 8;
        actor.character.stats.values[d2d::d2s::kLevel] = 20;
        actor.character.stats.values[d2d::d2s::kMana] = kMana;
        actor.attack_mon = 0; actor.attack_player = -1;
    }
    // The defense out of the way, or the rating.
    void sure(bool lands) {
        fight.monsters[0].stats.level = lands ? 1 : 200;
        fight.monsters[0].stats.armor_class = lands ? 0 : 1000000;
        actor.player_combat.ar_base = lands ? 1000000 : 1;
        actor.player_combat.attack_rating = lands ? 1000000 : 1;
    }
    [[nodiscard]] std::int64_t mana() const { return actor.character.stats.get(d2d::d2s::kMana); }
};

// A seed whose next to-hit roll is what's asked, at a chance of 5 or 95 %.
d2d::rules::Rng seed_rolling(bool lands) {
    for (std::uint32_t start = 1;; ++start) {
        d2d::rules::Rng seed{ start };
        auto peek = seed;
        const int first = peek(100), second = peek(100);
        if (lands ? first < 5 && second < 5 : first >= 95 && second >= 95) return seed;
    }
}
}  // namespace

int main() try {
    {
        Rig rig;
        rig.sure(false);
        rig.actor.attack_skill = kRabies;
        rig.actor.seed = seed_rolling(false);
        const bool started = rig.fight.start_swing(1000);
        assert(!started && rig.mana() == kMana && rig.actor.pmode < 0 && rig.actor.attack_mon < 0);
        std::puts("OK: a missed Rabies doesn't start");
    }
    for (const bool bites : { true, false }) {
        Rig rig;
        rig.sure(true);
        rig.actor.attack_skill = kRabies;
        rig.actor.seed = seed_rolling(true);
        const bool started = rig.fight.start_swing(1000);
        assert(started && rig.mana() == kMana - (10 << 8) && rig.actor.swing_skill == kRabies);
        rig.sure(bites);
        rig.actor.seed = seed_rolling(bites);
        auto& target = rig.fight.monsters[0];
        const auto before = target.life_fine();
        rig.fight.hit(1200);
        assert((target.life_fine() < before) == bites);
        assert(target.poison_until == 1200 + 10 * 40 && target.poison_rate > 0);
    }
    std::puts("OK: a started one infects, its bite landing or not");

    for (const bool rolled_hit : { true, false }) {
        Rig rig;
        rig.sure(rolled_hit);
        rig.actor.attack_skill = kFeralRage;
        rig.actor.seed = seed_rolling(rolled_hit);
        const bool started = rig.fight.start_swing(1000);
        assert(started && rig.mana() == kMana - (3 << 8));
        assert(rig.actor.hit_records.find({ 0, rig.actor.id }, { 1, 90 }) != nullptr);
        rig.sure(!rolled_hit);                                   // changes after the start count for nothing
        rig.actor.seed = seed_rolling(!rolled_hit);
        auto& target = rig.fight.monsters[0];
        const auto before = target.life_fine();
        rig.fight.hit(1200);
        assert((target.life_fine() < before) == rolled_hit);
        assert(rig.actor.hit_records.nodes.empty());
    }
    std::puts("OK: Feral Rage keeps the blow it started with");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_shape_strikes: %s\n", error.what());
    return 1;
}
