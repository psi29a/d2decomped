// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Which monster Taunt (do 71, FUN_005d8570) takes. `--taunt-pick` is the d2d
// side of tools/emu/taunt_pick.py: it reads its cases (`cx cy clicked n
// (x y kind) x n`, subtiles 0..499; kind 0 a monster Taunt takes, 1 an ally,
// 2 a champion, 3 a corpse, 4 a neutral one) and prints each with `| i j`,
// the monster holding Taunt's state after Fight::spot and the one whose
// leader is gone (leader_lost; `-` none): the player at the caster's
// subtile, the monsters in case order in one room, the clicked one as
// attack_mon. Typed-in rows (test_data.hpp); no game data. Without
// arguments, fixed cases: the unit cast at when Taunt takes it, else the
// nearest it takes within 20 subtiles of the caster, the newest of equals.

#include <ai/units.hpp>
#include <case_input.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <monsters.hpp>
#include <outdoor.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <uniques.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iostream>
#include <sstream>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kTaunt = 137, kZombie = 1, kMapTiles = 100;   // 500 x 500 subtiles
enum Kind { kTaken, kAlly, kChampion, kCorpse, kNeutral };

struct Unit { int x = 0, y = 0, kind = kTaken; };

// The typed-in rows: Taunt (srvdofunc 71) and a monster any curse takes (mWL, its think swappable).
d2d::test::TestData rows() {
    d2d::test::TestData test;
    auto& taunt = test.skill(kTaunt, "Taunt");
    taunt.auratarget = "taunt";
    taunt.srvdofunc = d2d::rules::ServerDoFunction::kTaunt;
    test.state("taunt", true);
    auto& zombie = test.monster(kZombie, "zombie1");
    zombie.can_walk = true;
    zombie.switch_ai = true;
    return test;
}

// One open level of one room, the player on it.
struct Scene {
    d2d::test::TestData test = rows();
    World world{ &test.data, -1, -1 };
    Level open;
    std::uint32_t now = 400000;

    Scene() {
        open.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
        open.walk.assign(std::size_t(kMapTiles * 5 * kMapTiles * 5), 0);
        open.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });
        world.level = &open;
        world.fight.enter(&open);
        world.fight.skill_level = [](int id) { return id == kTaunt ? 1 : 0; };
    }

    // Taunt cast by the player at subtile (caster_x, caster_y) on `units` (attack_mon `clicked`): the monster holding
    // its state and the one whose leader is gone, -1 none.
    std::pair<int, int> cast(int caster_x, int caster_y, int clicked, const std::vector<Unit>& units) {
        auto& fight = world.fight;
        auto& actor = *world.actor;
        fight.monsters.clear();
        for (std::size_t k = 0; k < units.size(); ++k) {
            auto& monster = fight.monsters.emplace_back();
            monster.type = kZombie;
            monster.id = 900 + int(k);
            monster.stats.hit_points = monster.hit_points = 100;
            monster.mode = "NU";
            monster.unit.x = (float(units[k].x) + 0.5f) / 5;
            monster.unit.y = (float(units[k].y) + 0.5f) / 5;
            if (units[k].kind == kAlly) monster.align = 2;
            if (units[k].kind == kNeutral) monster.align = 1;
            if (units[k].kind == kChampion) monster.boss = d2d::rules::Boss::champion;
            if (units[k].kind == kCorpse) { monster.hit_points = 0; monster.mode = "DD"; }
        }
        actor.player.x = (float(caster_x) + 0.5f) / 5;
        actor.player.y = (float(caster_y) + 0.5f) / 5;
        actor.attack_mon = clicked;
        now += 4000;
        fight.spot(*test.data.skills.get(kTaunt), now, fight.player_caster(kTaunt));
        int taken = -1, lost = -1;
        for (std::size_t k = 0; k < fight.monsters.size(); ++k) {
            if (fight.monsters[k].curse.skill == kTaunt && now < fight.monsters[k].curse.until) taken = int(k);
            if (fight.monsters[k].leader_lost) lost = int(k);
        }
        return { taken, lost };
    }
};

// --taunt-pick: reads taunt_pick.py's cases and prints each with the monster taunted.
int pick_cases() {
    Scene scene;
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        std::istringstream fields(line);
        int caster_x = 0, caster_y = 0, clicked = 0, count = 0;
        constexpr int kMaxUnits = 8, kLast = kMapTiles * 5 - 1;    // a subtile on the level: Fine's 16.16 holds it
        if (!d2d::test::read_in(fields, caster_x, 0, kLast) || !d2d::test::read_in(fields, caster_y, 0, kLast) || !(fields >> clicked)
            || !d2d::test::read_in(fields, count, 0, kMaxUnits) || clicked < -1 || clicked >= count) {
            std::fprintf(stderr, "malformed case: %s\n", line.c_str());
            return 1;
        }
        std::vector<Unit> units(static_cast<std::size_t>(count));
        for (auto& unit : units)
            if (!d2d::test::read_in(fields, unit.x, 0, kLast) || !d2d::test::read_in(fields, unit.y, 0, kLast)
                || !d2d::test::read_in(fields, unit.kind, int(kTaken), int(kNeutral))) {
                std::fprintf(stderr, "malformed case: %s\n", line.c_str());
                return 1;
            }
        const auto [taken, lost] = scene.cast(caster_x, caster_y, clicked, units);
        const auto shown = [](int index) { return index < 0 ? std::string("-") : std::to_string(index); };
        std::printf("%s | %s %s\n", line.c_str(), shown(taken).c_str(), shown(lost).c_str());
    }
    return 0;
}

// The fixed cases, the caster at subtile (200, 200): the monster holding Taunt's state and the one whose leader is gone.
int checks() {
    Scene scene;
    const auto cast = [&](int clicked, const std::vector<Unit>& units) { return scene.cast(200, 200, clicked, units); };
    using Took = std::pair<int, int>;
    const Took within = cast(-1, { { 212, 200, kTaken } });
    assert(within == Took(0, 0));                                                    // none cast at: the one within 20
    const Took on_radius = cast(-1, { { 220, 200, kTaken } });
    assert(on_radius == Took(0, 0));                                                 // on the radius: 400 <= 400
    const Took past = cast(-1, { { 221, 200, kTaken } });
    assert(past == Took(-1, -1));                                                    // a subtile past it: none
    const Took diagonal_in = cast(-1, { { 212, 216, kTaken } });
    assert(diagonal_in == Took(0, 0));                                               // 144 + 256
    const Took diagonal_out = cast(-1, { { 213, 216, kTaken } });
    assert(diagonal_out == Took(-1, -1));                                            // 169 + 256
    const Took refused = cast(0, { { 203, 200, kChampion }, { 215, 200, kTaken } });
    assert(refused == Took(1, 1));                                                   // cast at one it refuses: the nearest
    const Took ally = cast(0, { { 203, 200, kAlly }, { 215, 200, kTaken } });
    assert(ally == Took(1, 1));                                                      // cast at an ally: the same
    const Took corpse = cast(-1, { { 202, 200, kCorpse }, { 210, 200, kTaken } });
    assert(corpse == Took(1, 1));                                                    // a corpse isn't taken
    const Took equals = cast(-1, { { 203, 204, kTaken }, { 204, 203, kTaken } });
    assert(equals == Took(1, 1));                                                    // equals: the newest, walked first
    const Took far_cast_at = cast(1, { { 205, 200, kTaken }, { 230, 200, kTaken } });
    assert(far_cast_at == Took(1, 1));                                               // cast at one it takes: that one, however far
    // A neutral one (confused, attracted) is picked, FUN_005c35c0 refuses the put (0x5c35e4), and its leader goes
    // all the same (FUN_005dd330 at 0x5d8718).
    const Took neutral_cast_at = cast(0, { { 203, 200, kNeutral }, { 202, 200, kTaken } });
    assert(neutral_cast_at == Took(-1, 0));
    const Took neutral_nearest = cast(-1, { { 203, 200, kNeutral }, { 210, 200, kTaken } });
    assert(neutral_nearest == Took(-1, 0));
    std::puts("OK: Taunt takes the unit cast at, else the nearest within 20 subtiles of the caster, and clears its leader "
              "put or not (FUN_005d8570, FUN_0056bbc0)");
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1 && std::string_view(argv[1]) == "--taunt-pick") return pick_cases();
    return checks();
} catch (const std::exception& error) {
    std::printf("test_taunt_pick: %s\n", error.what());
    return 1;
}
