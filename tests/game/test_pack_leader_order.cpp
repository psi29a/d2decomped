// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Packs whose units die in one frame, or one leader after the other: each leader's list is dealt with in the order
// they died (DT's start, FUN_005a6520 -> FUN_0058f6c0), whatever kills them, and one given a list hands it on in turn
// (FUN_0058f530 sets both bits on it), whatever its row. The REAL set_mode and Fight::boss_events on made-up rows:
// runs without the MPQs.
#include <ai.hpp>
#include <ai/units.hpp>
#include <cues.hpp>
#include <fight.hpp>
#include <level.hpp>
#include <loot.hpp>
#include <montypes.hpp>
#include <rules.hpp>
#include <test_data.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::game;

namespace {

constexpr int kLeaderRow = 1, kMemberRow = 2;            // BossXfer is the leader's row's only
constexpr int kFirstId = 10;

// A leader and three members (ids 10..13) in a fight; `run` is given it.
struct Pack {
    d2d::test::TestData fixture;
    Level level;
    const Level* level_ptr = &level;
    d2d::rules::Rng random{ 7 };
    Cues cues;
    Loot loot;
    Fight::Hero hero;                                    // a kill counts the players
    Fight fight;

    // The rows and the pack, its list the ids 13, 12, 11 (the last made first).
    Pack() : loot{ &fixture.data, level_ptr, random, cues }, fight{ &fixture.data, level_ptr, random, loot, cues } {
        cues.game_data = &fixture.data;
        fixture.mon_level(1, 100, 10, 10, 10);
        auto& leads = fixture.monster(kLeaderRow, "leads");
        leads.set_boss = leads.boss_xfer = true;
        fixture.monster(kMemberRow, "member");
        fight.mon_level = &level;
        hero.id = 1;
        fight.heroes = { &hero };
        fight.act_as(hero);
        for (int index = 0; index < 4; ++index) {
            auto& monster = fight.monsters.emplace_back();
            monster.id = kFirstId + index;
            monster.type = index == 0 ? kLeaderRow : kMemberRow;
            monster.hit_points = monster.stats.hit_points = 100;
            monster.party_owner = kFirstId;
            monster.leader = 0;
        }
    }
    // `index` starts to die.
    void die(std::size_t index, std::uint32_t now_ms) {
        fight.monsters[index].hit_points = 0;
        set_mode(fixture.data, fight.monsters[index], "DT", now_ms);
    }
    // Every unit's owner is `index`.
    [[nodiscard]] bool owned_by(int index) const {
        for (const auto& monster : fight.monsters)
            if (monster.party_owner != kFirstId + index || monster.leader != index) return false;
        return true;
    }
};

}  // namespace

// The list's head dead before its leader, a new leader's own death, and a leader killed by its mod.
int main() try {
    {   // the head dies, then the leader, in one frame: the corpse is given the list and keeps it
        Pack pack;
        pack.die(3, 1000);
        pack.die(0, 1000);
        pack.fight.boss_events({}, 1000);
        assert(pack.owned_by(3));
    }
    {   // the leader dies, then the head: the head was given the list, and hands it on to the oldest member
        Pack pack;
        pack.die(0, 1000);
        pack.die(3, 1000);
        pack.fight.boss_events({}, 1000);
        assert(pack.owned_by(1));
    }
    {   // the same a frame apart, the new leader's row without BossXfer
        Pack pack;
        pack.die(0, 1000);
        pack.fight.boss_events({}, 1000);
        assert(pack.owned_by(3));
        pack.die(3, 1040);
        pack.fight.boss_events({}, 1040);
        assert(pack.owned_by(1));
        pack.fight.boss_events({}, 1080);                 // once a death
        assert(pack.owned_by(1));
    }
    {   // killself's event (FUN_005a3aa0) kills the leader inside boss_events
        Pack pack;
        pack.fight.monsters[0].no_drop = true;
        pack.fight.monsters[0].killself_at = 1000;
        pack.fight.boss_events({}, 1000);
        assert(pack.fight.monsters[0].mode == "DT");
        assert(pack.owned_by(3));
    }
    std::puts("OK: packs' leaders in the order they died");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pack_leader_order: %s\n", error.what());
    return 1;
}
