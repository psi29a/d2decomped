// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A catapult's spotter dies once its catapult has (FUN_005ee040 asks FUN_005edf70 -> FUN_005429b0): the class 19
// before its own, dead in one of the three rooms behind it, up or put away. The cases and their answers are
// game.exe's (tools/emu/catapult_gone.py --out, which says how a row reads). Made-up monster rows: no game data.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <montypes.hpp>
#include <rules.hpp>
#include <spawning.hpp>
#include <test_data.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <iterator>
#include <sstream>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

struct Case { int spotter, own; const char* rooms; bool gone; };
constexpr Case kCases[] = {
#include "../catapult_gone_cases.inc"
};

constexpr int kFirstSpotter = 516, kOther = 453, kSide = 8;    // MonStats rows; a room's side, tiles

struct Scene {
    d2d::test::TestData fixture;
    Level level;
    Spawning::LevelState rooms;
    std::vector<Monster> pack;                                 // the spotter first

    Monster& stand(int type, int tile_x, int tile_y, const char* mode) {
        d2d::rules::Rng seed{ 0x5eed };
        auto& made = pack.emplace_back(make_monster(fixture.data, type, float(tile_x) + 1.5f, float(tile_y) + 1.5f, seed, 0));
        made.id = int(pack.size());
        made.mode = mode;
        if (made.mode != "NU") made.hit_points = 0;
        return made;
    }
    // One think, with a player too far off to call a strike on: whether it dies.
    bool dies() {
        std::array<Foe, 1> foes{};
        foes[0].id = 99; foes[0].x = pack[0].unit.x + 1.f; foes[0].y = pack[0].unit.y;
        foes[0].size = 2; foes[0].alive = true; foes[0].threat = 14;
        pack[0].aware = pack[0].first_sight = true;
        const Crowd crowd;
        std::vector<Missile> missiles;
        d2d::rules::Rng rng{ 7 };
        monster_update(fixture.data, level, pack[0], foes, rng, 40000, 0.04f, crowd, missiles, pack, nullptr, nullptr, nullptr, &rooms);
        return pack[0].mode == "DT";
    }
};

Scene make_scene() {
    Scene scene;
    auto& data = scene.fixture.data;
    data.mon_npc.resize(std::size_t(kFirstSpotter + 4));
    const auto add = [&](int row, const std::string& name) -> d2d::rules::MonType& {
        auto& type = scene.fixture.monster(row, name);
        type.size = 1;
        type.diff[0].aidist = 80;
        data.mon_npc[std::size_t(row)].shape = UnitShape::monster(1, false, false, false);
        return type;
    };
    for (int side = 0; side < 4; ++side) {
        auto& spotter = add(kFirstSpotter + side, "catapultspotter" + std::to_string(side + 1));
        spotter.ai_name = "CatapultSpotter";
        spotter.trans_lvl = side;
        spotter.diff[0].aip = { 0, 25, 0, 0, 0, 0, 0, 0 };      // it never strikes
        add(kFirstSpotter + side - 19, "catapult" + std::to_string(side + 1));
    }
    add(kOther, "minion1");
    scene.fixture.mon_level(1, 100, 10, 10, 10);
    scene.level.id = d2d::rules::level_ids::kFrigidHighlands;
    scene.level.ds1 = d2d::ds1::Map(50, 50, 1, 1);
    scene.level.walk.assign(std::size_t(50 * 5 * 50 * 5), 0);
    return scene;
}

void lay(Scene& scene, const Case& row) {
    scene.stand(row.spotter, row.own % 5 * kSide, row.own / 5 * kSide, "NU");
    std::istringstream text(row.rooms);
    int index = 0;
    for (std::string cell; text >> cell; ++index) {
        if (cell[0] == '.') continue;
        const int tile_x = index % 5 * kSide, tile_y = index / 5 * kSide;
        const bool wide = cell[0] == 'W' || cell[0] == 'B', away = cell[0] == 'A' || cell[0] == 'B';
        scene.level.rooms.push_back({ .x = tile_x, .y = tile_y, .width = wide ? 2 * kSide : kSide, .height = cell[0] == 'H' ? kSide / 2 : kSide });
        scene.rooms.live.push_back(!away);
        for (const char unit : cell.substr(1))
            scene.stand(unit == 'o' ? kOther : row.spotter - 19, tile_x, tile_y, unit == 'l' ? "NU" : unit == 't' ? "DT" : "DD");
    }
    assert(index == 25);
}

}  // namespace

int main() try {
    int differ = 0, gone = 0;
    for (const auto& row : kCases) {
        auto scene = make_scene();
        lay(scene, row);
        const bool dies = scene.dies();
        if (dies != row.gone && differ++ < 5) std::fprintf(stderr, "%d in room %d, %s: game.exe %d, d2d %d\n", row.spotter, row.own, row.rooms, int(row.gone), int(dies));
        gone += row.gone;
    }
    std::printf("%zu cases, %d with the catapult gone, %d differ\n", std::size(kCases), gone, differ);
    assert(differ == 0 && gone > 0);

    // One taken out of the game (Monster::gone) isn't a dead one.
    auto scene = make_scene();
    scene.level.rooms.push_back({ .x = 0, .y = 0, .width = kSide, .height = kSide });
    scene.level.rooms.push_back({ .x = kSide, .y = 0, .width = kSide, .height = kSide });
    scene.stand(kFirstSpotter + 1, kSide, 0, "NU");
    scene.stand(kFirstSpotter + 1 - 19, 0, 0, "DD").gone = true;
    assert(!scene.dies());
    std::printf("test_catapult_gone: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_catapult_gone: %s\n", error.what());
    return 1;
}
