// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A player's skill start with Skills.txt lineofsight (FUN_0056f640, 0x56f6eb..0x56f74b):
// the line from the target point to the caster under the row's mask (4: 0x804, a wall
// that stops missiles) refuses the start before the cost, with no cast mode. A wall that
// only stops walking (0x01) doesn't. Armageddon's (a self cast) runs from the command's
// point. The line itself is test_skill_sight's.

#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <limits>
#include <utility>

using namespace d2d::game;

namespace {

constexpr int kStaticField = 1, kArmageddon = 2, kNoSight = 3;

GameData rig_data() {
    GameData data;
    data.skills.rows = {
        { .id = 0, .name = "Attack", .srvdofunc = d2d::rules::ServerDoFunction::kAttack, .anim = "A1", .range = "h2h" },
        { .id = kStaticField, .name = "Static Field", .srvdofunc = d2d::rules::ServerDoFunction::kStaticField, .anim = "SC", .line_of_sight = 4 },
        { .id = kArmageddon, .name = "Armageddon", .srvdofunc = d2d::rules::ServerDoFunction::kStormAroundCaster, .anim = "SC", .line_of_sight = 4,
          .aurastate = "armageddon" },
        { .id = kNoSight, .name = "Static Field", .srvdofunc = d2d::rules::ServerDoFunction::kStaticField, .anim = "SC" },
    };
    return data;
}

struct Rig {
    GameData data = rig_data();
    Level field;
    World world{ &data, 5, 5 };
    Rig() {
        field.id = d2d::rules::level_ids::kBloodMoor;
        field.ds1 = d2d::ds1::Map(16, 16, 1, 1);
        field.walk.assign(80 * 80, 0);
        for (std::size_t row = 0; row < 80; ++row) {
            field.walk[row * 80 + 24] = 0x01;                  // stops walking only
            field.walk[row * 80 + 30] = 0x04;                  // stops missiles
        }
        world.level = &field;
        world.fight.enter(&field);
        world.fight.skill_level = [](int) { return 1; };
        world.actor->character.stats.values[d2d::d2s::kMana] = 20 * 256;
        world.actor->player.x = 4.5f;                          // subtile 22
        world.actor->player.y = 4.5f;
    }
};

}  // namespace

int main() try {
    {
        Rig rig;
        auto& actor = *rig.world.actor;
        const bool behind = rig.world.fight.cast_missile(kStaticField, 8.5f, 4.5f, 1000);    // subtile 42, past the 0x04 wall
        assert(!behind && actor.pmode < 0 && actor.owed.skill < 0);
        const bool walk_wall = rig.world.fight.cast_missile(kStaticField, 5.5f, 4.5f, 1000); // subtile 27: only the 0x01 wall between
        assert(walk_wall && actor.pmode >= 0);
    }
    {
        Rig rig;
        const bool unsighted = rig.world.fight.cast_missile(kNoSight, 8.5f, 4.5f, 1000);     // no lineofsight: no test
        assert(unsighted);
    }
    {
        Rig rig;                                                                             // a named unit's spot, not the point sent
        const bool unit_behind = rig.world.fight.cast_missile(kStaticField, 5.5f, 4.5f, 1000, std::pair{ 8.5f, 4.5f });
        assert(!unit_behind && rig.world.actor->pmode < 0);
        const bool unit_clear = rig.world.fight.cast_missile(kStaticField, 8.5f, 4.5f, 1000, std::pair{ 5.5f, 4.5f });
        assert(unit_clear && rig.world.actor->pmode >= 0);
    }
    {
        Rig rig;                                                                             // a joined client's point that isn't one
        const bool nan_point = rig.world.fight.cast_missile(kStaticField, std::numeric_limits<float>::quiet_NaN(), 4.5f, 1000);
        const bool far_point = rig.world.fight.cast_missile(kStaticField, 1e30f, 4.5f, 1000);
        assert(!nan_point && !far_point && rig.world.actor->pmode < 0);
    }
    {
        Rig rig;
        auto& actor = *rig.world.actor;
        const bool point_behind = rig.world.fight.cast(kArmageddon, 1000, std::pair{ 8.5f, 4.5f });   // the command's point past the wall
        assert(!point_behind && actor.pmode < 0);
        const bool own_spot = rig.world.fight.cast(kArmageddon, 1000);                                 // its own spot
        assert(own_spot && actor.pmode >= 0);
    }
    std::puts("OK: lineofsight refuses a start behind a missile wall (FUN_0056f640)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_skill_sight_cast: %s\n", error.what());
    return 1;
}
