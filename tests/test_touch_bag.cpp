// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/touch/bag.cpp apps/d2d/input/touch/flick.cpp apps/d2d/input/touch/input.cpp apps/d2d/input/touch/layout.cpp apps/d2d/input/touch/pages.cpp
// The bag for thumbs: its parts on real screens, where a touch lands, and how a press becomes a tap or a drag.
#include "input/touch/bag.hpp"
#include "input/touch/layout.hpp"

#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <utility>
#include <vector>

int main() try {
    using namespace d2d::client::touch;
    struct Screen { float width, tall_mm; SafeInset inset; };
    for (const auto& screen : { Screen{ 1300, 72.4f, {} }, Screen{ 1300, 72.4f, { 60, 0, 60, 21 } }, Screen{ 1304, 66.9f, { 92, 0, 92, 30 } }, Screen{ 1066, 77.2f, {} } }) {
        viewport_width = screen.width;
        safe_inset = screen.inset;
        const float millimetre = 600.f / screen.tall_mm, least = millimetre * std::min(1.f, screen.tall_mm / 72.4f);   // the sizes are the S24 Ultra's; an iPhone, less tall, has all a little smaller
        for (const float left_edge : { 0.f, to_viewport_x(400.f) }) {     // alone, and beside a panel of the game's on the left
            const auto layout = bag_layout(left_edge);
            assert(layout.fits());
            assert(layout.panel.x >= left_edge - .01f && layout.panel.x + layout.panel.width == viewport_width);
            if (left_edge == 0.f) {
                assert(layout.panel.x >= screen.width * .34f);              // the game keeps its side
                assert(layout.cell >= 7.f * least);
            }
            // The stash's and the cube's own panel beside it: whole squares, 5.8 mm at the least, and the gold window clear of the edges.
            if (left_edge == 0.f)
                for (const bool cube : { false, true }) {
                    const auto side = side_layout(layout, cube ? 3 : 6, cube ? 4 : 8, cube);
                    assert(side.shown() && side.panel.x >= safe_inset.left - .01f && (cube || (side.gold.width >= 9.f * millimetre && side.gold.x + side.gold.width <= side.all.x)) && side.panel.x + side.panel.width <= layout.panel.x + .01f && side.cell >= 5.8f * millimetre);
                    const auto last = side.cells(side.columns - 1, side.rows - 1, 1, 1);
                    assert(side_spot(side, last.centre_x(), last.centre_y()).part == BagPart::SideCell && side_cell(side, last.centre_x(), last.centre_y(), 1, 1) == std::pair(side.columns - 1, side.rows - 1));
                    assert(cube ? side_spot(side, side.close.centre_x(), side.close.centre_y()).part == BagPart::SideClose : !side.close.shown());
                    assert(cube ? side_spot(side, side.transmute.centre_x(), side.transmute.centre_y()).part == BagPart::Transmute : !side.transmute.shown());
                    const auto window = gold_window(layout, !cube).window;
                    assert(window.x >= 0.f && window.y >= 0.f && window.y + window.height <= 600.f);
                }
            // Every part is on the safe area, but at the foot, where most of each is, and none is over another.
            std::vector<Box> parts{ layout.close, layout.fill, layout.gold, layout.grid };
            parts.insert(parts.end(), layout.tabs.begin(), layout.tabs.end());
            parts.insert(parts.end(), layout.sets.begin(), layout.sets.end());
            parts.insert(parts.end(), layout.belt.begin(), layout.belt.end());
            parts.insert(parts.end(), layout.slots.begin() + 1, layout.slots.end() - 2);   // the other set has only its number
            for (std::size_t one = 0; one < parts.size(); ++one) {
                const auto& box = parts[one];
                assert(box.x >= layout.panel.x && box.x + box.width <= viewport_width - safe_inset.right + .01f && box.y + box.height * .6f <= 600.f - safe_inset.bottom && box.y + box.height <= 592.f);
                for (std::size_t two = one + 1; two < parts.size(); ++two) {
                    const auto& other = parts[two];
                    assert(box.x >= other.x + other.width || other.x >= box.x + box.width || box.y >= other.y + other.height || other.y >= box.y + box.height);
                }
            }
            if (left_edge == 0.f) assert(layout.tabs[0].width >= 9.f * least && layout.close.width >= 9.f * least && layout.sets[0].height >= 7.f * least);
            if (layout.life.shown()) assert(layout.life.x + layout.life.width <= layout.panel.x && bag_spot(layout, layout.life.centre_x(), layout.life.centre_y()).part == BagPart::Life);
            // Only the set in hand has slots; a number, over either hand, stands for its set, and that hand's side goes first.
            const std::array hands{ 4, 5, 11, 12 };
            assert(!layout.slots[11].shown() && !layout.slots[12].shown());
            for (const bool second : { false, true }) {
                const auto now = bag_layout(left_edge, second);
                for (std::size_t number = 0; number < 4; ++number) {
                    const auto& box = now.sets[number];
                    assert((bag_spot(now, box.centre_x(), box.centre_y()) == BagSpot{ BagPart::Set, int(number % 2) }));
                    const bool in_hand = (number % 2 == 1) == second, left = number >= 2;
                    assert(nearest_slot(now, box.centre_x(), box.centre_y(), hands) == (in_hand ? 4 : 11) + int(left));
                    assert(nearest_slot(now, box.centre_x(), box.centre_y(), std::array{ 4, 11 }) == (in_hand ? 4 : 11));   // the one hand it fits, from either side
                }
            }
            for (int slot = 1; slot <= 10; ++slot) {
                const auto& box = layout.slots[std::size_t(slot)];
                assert((bag_spot(layout, box.centre_x(), box.centre_y()) == BagSpot{ BagPart::Slot, slot }));
            }
            assert((bag_spot(layout, viewport_width - 1.f, layout.tabs[2].centre_y()) == BagSpot{ BagPart::Tab, 2 }));    // the glass's edge is the tab's
            assert(bag_spot(layout, viewport_width - 1.f, viewport_height - 1.f).part == BagPart::Close);
            assert(bag_spot(layout, layout.panel.x - 1.f, 300.f).part == BagPart::None);
            assert(bag_spot(layout, layout.grid.x + 2.f, layout.grid.y + 2.f).part == BagPart::Cell);
            // A 2 x 3 item held by its middle, and at the grid's ends.
            const auto held_at = [&](float column, float row) { return bag_cell(layout, layout.grid.x + column * layout.cell, layout.grid.y + row * layout.cell, 2, 3); };
            assert(held_at(5.f, 1.5f) == std::pair(4, 0) && held_at(5.4f, 1.6f) == std::pair(4, 0) && held_at(0.f, 0.f) == std::pair(0, 0) && held_at(10.f, 4.f) == std::pair(8, 1));
            // Let go on a slot's edge: that slot. Further off, or on another: none.
            const std::array rings{ 6, 7 };
            const auto &ring = layout.slots[7], &other = layout.slots[6];
            assert(nearest_slot(layout, ring.centre_x(), ring.y - ring.width * .2f, rings) == 7 && nearest_slot(layout, other.x + other.width + 3.f, other.centre_y(), rings) == 6);
            assert(nearest_slot(layout, layout.slots[1].centre_x(), layout.slots[1].centre_y(), rings) == -1);
            assert(nearest_slot(layout, layout.slots[1].centre_x(), layout.slots[1].centre_y(), hands) == -1);
            assert(nearest_slot(layout, 0.f, 0.f, {}) == -1);
        }
    }
    // At a shop: side by side with squares of 5.3 mm or more, else one in the other's place and two buttons to turn.
    for (const auto& screen : { Screen{ 1300, 72.4f, {} }, Screen{ 1300, 72.4f, { 60, 0, 0, 0 } }, Screen{ 1300, 72.4f, { 60, 0, 60, 21 } }, Screen{ 1066, 77.2f, {} } }) {
        viewport_width = screen.width;
        safe_inset = screen.inset;
        const auto bag = bag_layout(bag_edge_at_shop());
        const auto shop = shop_layout(bag);
        assert(bag.fits() && shop.shown() && shop.alone == (screen.width < 1200.f) && shop.panel.x >= safe_inset.left - .01f);
        assert(shop.cell >= 5.3f * 600.f / screen.tall_mm);
        if (!shop.alone) assert(shop.panel.x + shop.panel.width <= bag.panel.x + .01f);
        else for (int side = 0; side < 2; ++side) assert((shop_spot(shop, shop.turn[std::size_t(side)].centre_x(), shop.turn[std::size_t(side)].centre_y()) == BagSpot{ BagPart::Turn, side }));
        if (shop.alone) assert(shop.turn[0].x >= 0.f && shop.turn[1].x + shop.turn[1].width <= bag.panel.x && shop.turn[1].y >= shop.turn[0].y + shop.turn[0].height);
        const std::array<std::pair<Box, BagPart>, 5> parts{ { { shop.repair, BagPart::Repair }, { shop.repair_all, BagPart::RepairAll }, { shop.gamble, BagPart::Gamble }, { shop.several, BagPart::Several }, { shop.grid, BagPart::ShopCell } } };
        for (const auto& [box, part] : parts) {
            assert(shop_spot(shop, box.centre_x(), box.centre_y()).part == part);
            assert(box.x >= shop.panel.x && box.x + box.width <= shop.panel.x + shop.panel.width && box.y + box.height <= 600.f);
        }
        assert(shop.close.shown() == shop.alone && (!shop.alone || shop_spot(shop, shop.close.centre_x(), shop.close.centre_y()).part == BagPart::ShopClose));
        for (int tab = 0; tab < 4; ++tab) assert((shop_spot(shop, shop.tabs[std::size_t(tab)].centre_x(), 20.f) == BagSpot{ BagPart::ShopTab, tab }));
        // The mercenary's gear, over the same bag: its slots by body part, a fourth for a shield.
        for (const bool shield : { false, true }) {
            const auto merc = merc_layout(shield);
            assert(merc.fits() && merc.merc && merc.slots[5].shown() == shield && !merc.belt[0].shown());
            for (const int slot : { 1, 3, 4 }) assert((bag_spot(merc, merc.slots[std::size_t(slot)].centre_x(), merc.slots[std::size_t(slot)].centre_y()) == BagSpot{ BagPart::Merc, slot }));
            assert((bag_spot(merc, merc.worn.x + 3.f, merc.worn.y + 3.f) == BagSpot{ BagPart::Merc, 0 }) && bag_spot(merc, merc.values.centre_x(), merc.values.centre_y()).part == BagPart::MercValues);
            assert(bag_spot(merc, merc.potion.centre_x(), merc.potion.centre_y()).part == BagPart::MercPotion && bag_spot(merc, merc.life.centre_x(), merc.life.centre_y()).part == BagPart::Life);
            assert(merc.potion.y + merc.potion.height <= merc.life.y && merc.potion.x + merc.potion.width <= merc.panel.x && merc.worn.y + merc.worn.height <= merc.grid.y);
        }
    }
    safe_inset = {};
    viewport_width = 800.f;
    assert(!bag_layout(400.f).fits());                       // no room beside a panel there: the game's own is used
    BagPress press;
    press.begin(3, 42, { BagPart::Cell }, 100.f, 100.f, 1000);
    const bool early = press.move(104.f, 100.f);
    assert(!early && press.quick(1200) && !press.quick(1400));
    const bool begins = press.move(115.f, 100.f), again = press.move(130.f, 100.f);
    assert(begins && !again && press.dragging && !press.quick(1100));
    DoubleTap taps;
    struct Tap { int item; std::uint32_t when; bool twice; };
    for (const auto& [item, when, twice] : { Tap{ 42, 1000, false }, Tap{ 42, 1200, true }, Tap{ 42, 1300, false }, Tap{ 7, 1400, false }, Tap{ 7, 2000, false }, Tap{ -1, 3000, false }, Tap{ -1, 3100, false } }) {
        const bool found = taps.tap(item, when);
        assert(found == twice);
    }
    // What's dragged is larger, under the finger, and whole on the screen; it grows from its own size.
    viewport_width = 1300.f;
    viewport_height = 600.f;
    for (const auto& size : { std::pair{ 1, 1 }, std::pair{ 2, 3 }, std::pair{ 1, 4 } })
        for (float x = 10.f; x < viewport_width; x += 60.f)
            for (float y = 10.f; y < viewport_height; y += 45.f) {
                const auto box = carried_box(x, y, size, 58.f);
                assert(box.x >= 0.f && box.y >= 0.f && box.x + box.width <= viewport_width && box.y + box.height <= viewport_height && box.contains(x, y));
                assert(std::max(box.width, box.height) >= 115.f);
            }
    assert(carried_box(700.f, 300.f, { 2, 2 }, 58.f).centre_y() < 275.f && carried_box(700.f, 300.f, { 2, 2 }, 58.f).centre_y() > 255.f);
    assert(std::abs(carried_box(700.f, 300.f, { 2, 3 }, 58.f, 0.f).height - 174.f) < .1f && std::abs(carried_box(700.f, 300.f, { 2, 3 }, 58.f, 0.f).centre_y() - 300.f) < 1.f);
    // The window for an NPC's service, beside the bag: its slot and two buttons, none where they'd be small.
    for (const float width : { 1300.f, 1067.f, 800.f }) {
        viewport_width = width;
        viewport_height = 600.f;
        const auto bag = bag_layout(0.f);
        const auto work = work_layout(bag);
        if (!work.shown()) { assert(width < 1000.f); continue; }
        assert(work.panel.x >= 0.f && work.panel.x + work.panel.width <= bag.panel.x + .1f);
        assert(work.act.height >= 74.f * bag.scale && work.cancel.width >= 75.f * bag.scale && work.act.x + work.act.width <= work.cancel.x && work.cancel.x + work.cancel.width <= bag.panel.x);
        assert(work.slot.y + work.slot.height <= work.words.y && work.words.y + work.words.height <= work.act.y);
        const auto part = [&](const Box& box) { return work_spot(work, box.centre_x(), box.centre_y()).part; };
        assert(part(work.act) == BagPart::WorkDo && part(work.cancel) == BagPart::WorkCancel && part(work.slot) == BagPart::WorkSlot && part(work.words) == BagPart::Work);
        assert(work_spot(work, work.panel.x - 5.f, 300.f).part == BagPart::None);
    }
    assert(card_top(300.f, 200.f, 8.f, 8.f, 592.f) == 200.f && card_top(50.f, 200.f, 8.f, 8.f, 592.f) == 8.f && card_top(580.f, 200.f, 8.f, 8.f, 592.f) == 392.f);
    assert(card_top(50.f, 200.f, 120.f, 8.f, 592.f) == 120.f);        // clear of a shop's tabs
    assert(card_top(50.f, 560.f, 120.f, 8.f, 592.f) == 32.f);         // too tall for that: over them, its buttons on the screen
    assert(card_top(50.f, 700.f, 120.f, 8.f, 592.f) == 8.f);
    assert(gold_step(0) == 1 && gold_step(150) == 10 && gold_step(9000) == 1000 && gold_step(990000) == 100000);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_bag: %s\n", error.what());
    return 1;
}
