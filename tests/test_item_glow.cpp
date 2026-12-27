// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game dt1 palette font dc6 dcc cof picture
// test-sources: apps/d2d/common.cpp apps/d2d/scene/render.cpp apps/d2d/render/canvas.cpp apps/d2d/render/object_frames.cpp apps/d2d/render/draw_list.cpp apps/d2d/render/perspective.cpp apps/d2d/render/tile_blit.cpp apps/d2d/render/hit_flash.cpp apps/d2d/render/item_glow.cpp apps/d2d/render/world_view.cpp
// test-includes: apps/d2d
// d2d's glow on ground items (deviations.md #34): what glows and how much, and its light added to the ground round it.
#include "common.hpp"
#include "render/draw_list.hpp"
#include "render/item_glow.hpp"
#include "render/world_view.hpp"
#include "scene.hpp"

#include <dc6.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <item_text.hpp>
#include <rules.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <exception>
#include <optional>
#include <stdexcept>
#include <vector>

namespace {
void check(bool right, const char* what) { if (!right) throw std::runtime_error(what); }
}  // namespace

int main() try {
    using namespace d2d::client;
    using d2d::game::text_rgb;
    d2d::rules::Tables tables;
    tables.item_info["r01"].type = tables.item_info["r25"].type = tables.item_info["r26"].type = "rune";
    tables.item_base["r01"].level = 11;
    tables.item_base["r25"].level = 54;
    tables.item_base["r26"].level = 55;
    tables.item_base["vip"].quest = 1;
    const auto glow_of = [&](const char* code, int colour) { return item_glow(tables, code, text_rgb(colour)); };
    check(!glow_of("cap", d2d::game::kTextWhite) && !glow_of("cap", d2d::game::kTextGrey), "plain items don't glow");
    const auto magic = glow_of("cap", d2d::game::kTextBlue), rare = glow_of("cap", d2d::game::kTextYellow);
    const auto set = glow_of("cap", d2d::game::kTextGreen), unique = glow_of("cap", d2d::game::kTextGold);
    check(magic && rare && set && unique && magic->strength < rare->strength && rare->strength < unique->strength, "better glows brighter");
    check(set->beam && unique->beam && !rare->beam && !magic->beam, "a beam over sets and uniques");
    const auto low = glow_of("r01", d2d::game::kTextOrange), high = glow_of("r26", d2d::game::kTextOrange);
    const auto below = glow_of("r25", d2d::game::kTextOrange);
    check(low && below && high && !low->beam && !below->beam && high->beam, "... and high runes");
    const auto crafted = glow_of("cap", d2d::game::kTextOrange);
    check(crafted && !crafted->beam, "none over a crafted item");
    const auto quest = glow_of("vip", d2d::game::kTextGold), easier = glow_of("vip", d2d::game::kTextRed);
    check(quest && quest->beam && easier && easier->beam && !glow_of("cap", d2d::game::kTextRed), "a quest item's, whichever difficulty it's from");

    const auto painted = [&](const ItemGlow& glow, std::uint32_t since_ms, bool beam) {
        std::vector<std::uint8_t> frame(std::size_t(kScreenWidth) * kScreenHeight * 4, 20);
        DrawList list;
        if (beam) list_beam(list, glow, 400, 300, 550, since_ms);
        else list_glow(list, glow, 400, 300, since_ms);
        paint(frame, list);
        return frame;
    };
    const auto green = [](const std::vector<std::uint8_t>& frame, int x, int y) { return int(frame[(std::size_t(y) * kScreenWidth + std::size_t(x)) * 4 + 1]); };
    const auto lit = painted(*set, 2400, false);
    check(green(lit, 400, 300) > green(lit, 430, 300) && green(lit, 430, 300) > 20 && green(lit, 480, 300) == 20 && green(lit, 400, 340) == 20, "brightest in the middle, gone at the edge");
    check(painted(*set, 0, false) == std::vector<std::uint8_t>(lit.size(), 20), "it comes up once the item drops");
    const auto beam = painted(*set, 2400, true);
    check(green(beam, 400, 280) > green(beam, 400, 150) && green(beam, 400, 150) > 20 && green(beam, 400, 310) == 20 && green(beam, 420, 280) == 20, "up from the item, fading");
    check(painted(*rare, 2400, true) == std::vector<std::uint8_t>(lit.size(), 20), "none over a rare");

    // In the world: an item dx, dy cells from the camera, in the middle of the view.
    std::vector<std::byte> file(24 + 4 + 32 + 2);
    const auto put = [&](std::size_t offset, std::uint32_t value) { std::memcpy(file.data() + offset, &value, sizeof(value)); };
    put(0, 6); put(16, 1); put(20, 1); put(24, 28);
    put(32, 1); put(36, 1); put(56, 2);
    file[60] = std::byte{ 1 }; file[61] = std::byte{ 1 };
    const d2d::dc6::Sprite sprite(file);
    d2d::game::Level level;
    level.ds1 = d2d::ds1::Map(1, 1, 0, 0);
    const Scene scene;
    const auto listed = [&](const std::optional<ItemGlow>& glow, float cells) {
        Unit unit;
        unit.x = unit.y = cells;
        unit.npc = -1000;
        unit.sprite = &sprite;
        unit.glow = glow;
        DrawList list;
        list_world(list, kScreenWidth, scene, level, 0, 0, 2400, { &unit, 1 }, -1, -1, nullptr, nullptr, nullptr, nullptr);
        std::vector<int> heights;
        for (const auto& draw : list.draws) heights.push_back(draw.height);
        return heights;
    };
    check(listed(set, 0) == std::vector{ 72, kBeamHeight, 1 }, "on the floor first, then the beam, then the item");
    check(listed(std::nullopt, 0) == std::vector{ 1 }, "a plain item alone");
    check(std::ranges::contains(listed(set, 8), kBeamHeight) && !std::ranges::contains(listed(set, 8), 1), "a beam shows with its item below the view");
    check(!std::ranges::contains(listed(rare, 8), 1) && !std::ranges::contains(listed(set, 12), kBeamHeight), "... till it's below too");

    g_item_glow = false;
    check(!glow_of("cap", d2d::game::kTextGold), "the toggle turns it off");
    std::puts("test_item_glow: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_item_glow: %s\n", error.what());
    return 1;
}
