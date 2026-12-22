// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Hydra's start (srvstfunc 14, FUN_005c9220): the caster in a room, the target
// point in that room or its near list (FUN_00463740), and that room not a
// town's (FUN_0061ab00), with no InTown pass. A refused start makes
// FUN_0056f640 return before the cost: Fight::cast_summon spends nothing.

#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

namespace {

constexpr int kHydraSkill = 1;

struct Rig {
    GameData data;
    World world{ &data, 5, 5 };
    Level field;
    Level camp;
};

// A caster at (4.5, 4.5) in a Blood Moor of one 16 x 16 room, with the camp's one room beside it to the west.
void enter(Rig& rig) {
    rig.data.skills.rows = {
        { .id = 0, .name = "Attack", .srvdofunc = d2d::rules::ServerDoFunction::kAttack, .anim = "A1", .range = "h2h" },
        { .id = kHydraSkill, .name = "Hydra", .srvstfunc = d2d::rules::ServerStartFunction::kHydra,
          .srvdofunc = d2d::rules::ServerDoFunction::kHydra, .anim = "SC", .mana = 3, .summon = "hydra1" },
    };
    rig.data.monsters.types.resize(1);
    rig.data.monsters.by_id["hydra1"] = 0;
    rig.field.id = d2d::rules::level_ids::kBloodMoor;
    rig.field.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    rig.field.walk.assign(80 * 80, 0);
    rig.field.world_x = 100;
    rig.field.world_y = 40;
    rig.camp.id = d2d::rules::level_ids::kRogueEncampment;
    rig.camp.world_x = 84;
    rig.camp.world_y = 40;
    rig.camp.rooms.resize(1);
    rig.camp.rooms[0].width = 16;
    rig.camp.rooms[0].height = 16;
    rig.field.nearby.push_back({ &rig.camp, -16, 0 });
    rig.world.level = &rig.field;
    rig.world.fight.enter(&rig.field);
    rig.world.fight.skill_level = [](int) { return 1; };
    auto& actor = *rig.world.actor;
    actor.character.stats.values[d2d::d2s::kMana] = 20 * 256;
    actor.player.x = 4.5f;
    actor.player.y = 4.5f;
}

}  // namespace

int main() try {
    {
        Rig rig;
        enter(rig);
        auto& actor = *rig.world.actor;
        assert(!rig.world.fight.cast_summon(kHydraSkill, 60.f, 4.5f, 1000));      // past every near room
        assert(actor.character.stats.get(d2d::d2s::kMana) == 20 * 256 && actor.pmode < 0);
        assert(!rig.world.fight.cast_summon(kHydraSkill, -3.5f, 4.5f, 1000));     // in the camp's room: a town
        assert(actor.character.stats.get(d2d::d2s::kMana) == 20 * 256 && actor.pmode < 0);
        assert(rig.world.fight.cast_summon(kHydraSkill, 8.5f, 4.5f, 1000));       // in the caster's room: it starts and pays
        assert(actor.character.stats.get(d2d::d2s::kMana) == 17 * 256 && actor.pmode >= 0);
    }
    {
        Rig rig;                                                                   // a skill marked InTown still can't
        enter(rig);
        rig.data.skills.rows[kHydraSkill].in_town = true;
        assert(!rig.world.fight.cast_summon(kHydraSkill, -3.5f, 4.5f, 1000));
        assert(rig.world.actor->character.stats.get(d2d::d2s::kMana) == 20 * 256);
    }
    std::puts("OK: Hydra's start wants its point in a near room, not a town's (FUN_005c9220)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_hydra_start: %s\n", error.what());
    return 1;
}
