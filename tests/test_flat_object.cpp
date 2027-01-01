// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game dt1 palette font dc6 dcc cof
// test-sources: apps/d2d/common.cpp apps/d2d/render/canvas.cpp apps/d2d/render/draw_list.cpp apps/d2d/render/object_frames.cpp apps/d2d/render/perspective.cpp apps/d2d/render/tile_blit.cpp apps/d2d/render/hit_flash.cpp apps/d2d/render/item_glow.cpp apps/d2d/render/world_view.cpp apps/d2d/scene/render.cpp
// test-includes: apps/d2d
// An object lying flat (OrderFlag 1: a river's water, #1454) is drawn with the
// units' shadows and casts none (FUN_004dd7c0 → FUN_004dd600, FUN_004df510).
// Synthetic composites and tiles through list_world, without game data.
#include "common.hpp"
#include "render/draw_list.hpp"
#include "render/world_view.hpp"
#include "scene.hpp"

#include <cof.hpp>
#include <dcc.hpp>
#include <ds1.hpp>
#include <dt1.hpp>
#include <gamedata.hpp>

#include <array>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace {

using d2d::client::Scene;

// One layer (torso) that casts a shadow, one direction, one 4 x 4 frame.
Scene::PlayerAnim composite() {
    std::array<std::byte, 39> cof{};
    cof[0] = cof[1] = cof[2] = std::byte{ 1 };            // layers, frames, directions
    cof[28] = cof[29] = std::byte{ 1 };                   // the torso, its shadow byte
    cof[38] = std::byte{ 1 };                             // the draw order
    Scene::PlayerAnim anim;
    anim.cof = d2d::cof::Cof(cof);
    std::vector<d2d::dcc::Frame> frames;
    auto& frame = frames.emplace_back();
    frame.width = frame.height = 4;
    frame.box_top = -3;
    frame.pixels.assign(16, 1);
    anim.opened[1] = std::make_shared<d2d::dcc::Sprite>(d2d::dcc::Sprite::from_frames(1, 1, std::move(frames)));
    return anim;
}

// Fails the test with `what`.
void check(bool passed, const char* what) {
    if (!passed) throw std::runtime_error(what);
}

}  // namespace

// The order of a flat object's, a standing object's and a wall's draws.
int main() try {
    using namespace d2d::client;
    const Scene scene;
    const auto water = composite(), barrel = composite();
    d2d::dt1::Tile wall;
    wall.width = 160;
    wall.height = -160;
    wall.type = 1;
    wall.pixels.assign(std::size_t(160) * 160, 1);
    wall.blocks = { { 0, 0 } };
    d2d::game::Level level;
    level.ds1 = d2d::ds1::Map(2, 2, 0, 0);
    level.picks = { { { 0, 1, &wall } }, {}, {}, {} };   // a wall in the first cell

    // The barrel stands in the first cell, the water lies in the last one: by cells alone the water came after.
    std::vector<Unit> units;
    units.push_back({ 0.5F, 0.5F, &barrel });
    units.push_back({ 1.5F, 1.5F, &water });
    for (Unit& unit : units) unit.object = true;
    units[1].order = 1;

    DrawList list;
    list_world(list, kScreenWidth, scene, level, 1, 1, 0, units, -1, -1, nullptr, nullptr, nullptr, nullptr);
    const auto* water_pixels = water.opened[1]->frames()[0].pixels.data();
    const auto* barrel_pixels = barrel.opened[1]->frames()[0].pixels.data();
    std::vector<std::string> drawn;
    for (const Draw& draw : list.draws) {
        if (draw.pixels == water_pixels) drawn.emplace_back(draw.slanted ? "water's shadow" : "water");
        else if (draw.pixels == barrel_pixels) drawn.emplace_back(draw.slanted ? "barrel's shadow" : "barrel");
        else if (draw.pixels == wall.pixels.data()) drawn.emplace_back("wall");
    }
    for (const auto& name : drawn) std::printf("%s\n", name.c_str());
    check(drawn == std::vector<std::string>{ "barrel's shadow", "water", "wall", "barrel" },
          "the water lies under the walls and units, with no shadow");
    std::puts("test_flat_object: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_flat_object: %s\n", error.what());
    return 1;
}
