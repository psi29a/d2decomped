// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A skill's area walk (FUN_0056e780: the curses' do 30, Confuse, Attract), as tools/emu/area_walk.py runs game.exe's:
// `--area-walk` reads its cases (`px py r n (ux uy) x n`, subtiles) and prints each with the units in reach, in order
// (rules::area_reach: dx^2 + dy^2 <= r^2 on whole subtiles, radius 0 included). Without arguments, and with the MPQs
// (D2_MPQ_DIR), Amplify Damage through the real Fight::spot: a monster takes the curse by its subtile, not its exact
// spot.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iostream>
#include <memory>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;

namespace {

int area_cases() {
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        std::istringstream fields(line);
        int point_x = 0, point_y = 0, radius = 0, count = 0;
        if (!(fields >> point_x >> point_y >> radius >> count) || count < 0) { std::fprintf(stderr, "malformed case: %s\n", line.c_str()); return 1; }
        std::string out;
        for (int k = 0; k < count; ++k) {
            int unit_x = 0, unit_y = 0;
            if (!(fields >> unit_x >> unit_y)) { std::fprintf(stderr, "malformed case: %s\n", line.c_str()); return 1; }
            if (d2d::rules::area_reach(unit_x - point_x, unit_y - point_y, radius)) out += (out.empty() ? "" : " ") + std::to_string(k);
        }
        std::printf("%s | %s\n", line.c_str(), out.empty() ? "-" : out.c_str());
    }
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1 && std::string_view(argv[1]) == "--area-walk") return area_cases();
    using d2d::rules::area_reach;
    assert(area_reach(3, 4, 5) && !area_reach(4, 4, 5) && area_reach(0, 0, 0) && !area_reach(1, 0, 0));
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: the cast: no d2data.mpq in %s\n", data_dir.string().c_str()); return 0; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: the cast: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return 0; }
    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(*data, d2d::d2s::kNecromancer, "Curser", false, true, rng);
    character.character_class = d2d::d2s::kNecromancer;
    character.name = "Curser";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&*data, -1, -1);
    world->enter(character);
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    world->level = &open;
    world->fight.enter(&open);
    auto& fight = world->fight;
    const auto& amplify = *data->skills.get(data->skills.by_name.at("Amplify Damage"));
    fight.skill_level = [&](int id) { return id == amplify.id ? 1 : 0; };
    const int radius = fight.calc(amplify, amplify.aurarange, 1);
    // The point at subtile 1000's west edge; a monster `radius` subtiles east at its subtile's east edge: by their exact
    // spots more than the radius apart, by their subtiles exactly the radius (in); one a subtile further (out).
    const float point_x = (1000 + 0.01f) / 5, point_y = (1000 + 0.5f) / 5;
    const float edge_x = (float(1000 + radius) + 0.99f) / 5, beyond_x = (float(1000 + radius + 1) + 0.01f) / 5;
    fight.monsters.clear();
    const int zombie = data->monsters.row("zombie1");
    for (const float x : { edge_x, beyond_x }) {
        auto& foe = fight.monsters.emplace_back();
        foe.type = zombie; foe.id = 900 + int(fight.monsters.size()); foe.stats.hit_points = foe.hit_points = 100; foe.mode = "NU";
        foe.unit.x = x; foe.unit.y = point_y;
    }
    assert(std::hypot(edge_x - point_x, 0.f) * 5 > float(radius));       // out by the exact spots
    world->actor->cast_x = point_x;
    world->actor->cast_y = point_y;
    const std::uint32_t now = 400000;
    fight.spot(amplify, now, fight.player_caster(amplify.id));
    const auto cursed = [&](std::size_t index) { return fight.monsters[index].curse.skill == amplify.id && now < fight.monsters[index].curse.until; };
    std::printf("radius %d: edge cursed %d, beyond cursed %d\n", radius, int(cursed(0)), int(cursed(1)));
    assert(cursed(0) && !cursed(1));
    std::puts("OK: a curse's walk takes each unit by its subtile, dx^2 + dy^2 <= r^2 (FUN_0056e780)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_area_walk: %s\n", error.what());
    return 1;
}
