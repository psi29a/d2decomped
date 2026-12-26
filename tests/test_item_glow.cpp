// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game palette font dc6 dcc cof dt1 picture
// test-sources: apps/d2d/render/draw_list.cpp apps/d2d/render/item_glow.cpp
// test-includes: apps/d2d
// d2d's glow on ground items (deviations.md #34): what glows and how much, and its light added to the ground round it.
#include "common.hpp"
#include "render/draw_list.hpp"
#include "render/item_glow.hpp"

#include <item_text.hpp>
#include <rules.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <stdexcept>
#include <vector>

namespace {
void check(bool right, const char* what) { if (!right) throw std::runtime_error(what); }
}  // namespace

int main() try {
    using namespace d2d::client;
    using d2d::game::text_rgb;
    d2d::rules::Tables tables;
    tables.item_info["r01"].type = tables.item_info["r26"].type = "rune";
    tables.item_base["r01"].level = 11;
    tables.item_base["r26"].level = 55;
    const auto glow_of = [&](const char* code, int colour) { return item_glow(tables, code, text_rgb(colour)); };
    check(!glow_of("cap", d2d::game::kTextWhite) && !glow_of("cap", d2d::game::kTextGrey), "plain items don't glow");
    const auto magic = glow_of("cap", d2d::game::kTextBlue), rare = glow_of("cap", d2d::game::kTextYellow);
    const auto set = glow_of("cap", d2d::game::kTextGreen), unique = glow_of("cap", d2d::game::kTextGold);
    check(magic && rare && set && unique && magic->strength < rare->strength && rare->strength < unique->strength, "better glows brighter");
    check(set->beam && unique->beam && !rare->beam && !magic->beam, "a beam over sets and uniques");
    const auto low = glow_of("r01", d2d::game::kTextOrange), high = glow_of("r26", d2d::game::kTextOrange);
    check(low && high && !low->beam && high->beam, "... and high runes");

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

    g_item_glow = false;
    check(!glow_of("cap", d2d::game::kTextGold), "the toggle turns it off");
    std::puts("test_item_glow: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_item_glow: %s\n", error.what());
    return 1;
}
