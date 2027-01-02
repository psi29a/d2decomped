// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What comes right after a pack leader's death finds its list handed on, as game.exe does that inside the mode change
// (FUN_005a6520 -> FUN_0058f6c0): a unit Attract (FUN_005c3b90), Conversion (FUN_005d0350) or Revive (FUN_005c5430)
// takes, a level crossed, and the next monster's think. Each leader here dies after the frame's boss_events, or
// during its thinks. The REAL set_mode, casts, Fight::world and monsters_cross on made-up rows: runs without the MPQs.
#include <ai.hpp>
#include <ai/units.hpp>
#include <fight.hpp>
#include <level.hpp>
#include <montypes.hpp>
#include <skill_scene.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

namespace {

constexpr int kAttract = 86, kRevive = 95;
constexpr int kLeaderRow = 2, kFallenRow = 3, kDoomedRow = 4;   // a leader, the Fallen and a leader that dies as it thinks

// The made-up rows the casts and thinks read.
d2d::test::TestData rows() {
    d2d::test::TestData test;
    test.data.curse_divisor = { 1, 1, 1 };
    test.mon_level(1, 100, 10, 10, 10);
    auto& attract = test.skill(kAttract, "Attract");
    attract.auratarget = "attract";
    attract.srvdofunc = d2d::rules::ServerDoFunction::kAttract;
    attract.auralen = d2d::rules::compile_calc("300", test.data.skills.names);
    test.state("attract", true);
    auto& revive = test.skill(kRevive, "Revive");
    revive.srvdofunc = d2d::rules::ServerDoFunction::kRevive;
    revive.target_corpse = true;
    for (const int row : { kLeaderRow, kDoomedRow }) {
        auto& leads = test.monster(row, row == kLeaderRow ? "leads" : "doomed");
        leads.set_boss = leads.boss_xfer = true;
    }
    test.data.monsters.types[std::size_t(kDoomedRow)].ai_name = "7TIllusion";
    auto& fallen = test.monster(kFallenRow, "fallen");
    fallen.ai_name = "Fallen";
    for (auto& per_difficulty : fallen.diff) per_difficulty.aip[0] = 100;   // a leader near its target always taunts
    return test;
}

// A leader and two members (indices 0..2) in the scene; the list's head is the last, so the leader's heir is it.
struct Pack {
    d2d::test::SkillScene scene{ rows() };
    Fight& fight = scene.world.fight;

    // The leader of `leader_row` stands 30 subtiles from the player (past the 15 a dying unit scares Fallen in), the members of `member_row` next to the player.
    explicit Pack(int leader_row = kLeaderRow, int member_row = d2d::test::kZombie) {
        scene.stand(200, 200);
        for (int index = 0; index < 3; ++index) {
            auto& unit = scene.add(index == 0 ? 230 : 200 + index * 4, 200);
            unit.type = index == 0 ? leader_row : member_row;
            unit.party_owner = fight.monsters.front().id;
            unit.leader = 0;
        }
    }
    // `index` starts to die, its list not yet dealt with.
    void die(std::size_t index) {
        fight.monsters[index].hit_points = 0;
        set_mode(scene.test.data, fight.monsters[index], "DT", scene.now);
    }
    // Each unit's owner, as an index (-1 none).
    [[nodiscard]] std::array<int, 3> owners() const {
        std::array<int, 3> out{};
        for (std::size_t index = 0; index < out.size(); ++index) {
            const int owner = fight.monsters[index].party_owner;
            out[index] = owner < 0 ? -1 : owner - fight.monsters.front().id;
        }
        return out;
    }
};

using Owners = std::array<int, 3>;

}  // namespace

// The heir or another unit taken, a level crossed, and a think, each straight after the leader's death.
int main() try {
    {   // Attract on the heir: it owns the list by then, so it frees the others and keeps itself
        Pack pack;
        pack.die(0);
        pack.scene.cast(kAttract, 1, 2, 208, 200);
        assert(pack.fight.monsters[2].align == 1);
        assert((pack.owners() == Owners{ -1, -1, 2 }));
        pack.fight.boss_events({}, pack.scene.now);          // the death isn't dealt with again
        assert((pack.owners() == Owners{ -1, -1, 2 }));
    }
    {   // on the other member: it alone leaves the heir's list
        Pack pack;
        pack.die(0);
        pack.scene.cast(kAttract, 1, 1, 204, 200);
        assert((pack.owners() == Owners{ 2, -1, 2 }));
    }
    {   // Conversion (and Mind Blast, the same function) on the heir
        Pack pack;
        pack.die(0);
        pack.fight.turn_good(pack.fight.monsters[2], 40);
        assert((pack.owners() == Owners{ -1, -1, 2 }));
    }
    {   // the heir's own corpse, dead before its leader, revived: a corpse is given the list too
        Pack pack;
        pack.die(2);
        pack.die(0);
        const auto& skill = *pack.scene.test.data.skills.get(kRevive);
        pack.fight.summon_one(skill, d2d::test::kZombie, 1, pack.fight.calc_env(), d2d::test::at_subtile(208), d2d::test::at_subtile(200), pack.scene.now, 2);
        assert((pack.owners() == Owners{ -1, -1, 2 }));
    }
    {   // the members cross to the next level, the dead leader doesn't: the heir leads there
        Pack pack;
        pack.scene.open.id = 2;
        Level next;
        next.id = 3;
        pack.die(0);
        const int heir = pack.fight.monsters[2].id;
        pack.fight.monsters_cross(&next, 0, 0);
        const auto& crossed = pack.fight.kept.at(&next);
        assert(crossed.size() == 2);
        for (const auto& monster : crossed) assert(monster.party_owner == heir && monster.leader == 1);
    }
    {   // a pack that crossed and came back has a `gone` copy of each before it: the heir still frees the others
        Pack pack;
        auto& monsters = pack.fight.monsters;
        for (std::size_t index = 0; index < 3; ++index) {
            auto back = monsters[index];
            back.leader = 3;
            monsters[index].gone = true;
            monsters.push_back(std::move(back));
        }
        pack.die(3);
        pack.fight.turn_good(monsters[5], 40);
        assert(monsters[3].party_owner == -1 && monsters[4].party_owner == -1 && monsters[5].party_owner == monsters[5].id);
    }
    {   // a leader killed since the last frame: the heir thinks as a leader in this one (a Fallen's taunt, the group charging)
        Pack pack(kLeaderRow, kFallenRow);
        pack.die(0);
        pack.fight.world(true, pack.scene.now, 0.04f, Crowd{});
        assert(pack.fight.monsters[2].mode == "S2");
        assert(pack.fight.monsters[1].ai_command == 1);
    }
    {   // a leader its own think kills (FUN_005ea080): those that think after it in the frame find the heir leading
        Pack pack(kDoomedRow, kFallenRow);
        pack.fight.monsters[0].ai_state2 = 1;
        pack.fight.world(true, pack.scene.now, 0.04f, Crowd{});
        assert(pack.fight.monsters[0].mode == "DT");
        assert(pack.fight.monsters[2].mode == "S2");
    }
    std::puts("OK: a dead leader's list is handed on before anything else reads or changes it");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pack_leader_taken: %s\n", error.what());
    return 1;
}
