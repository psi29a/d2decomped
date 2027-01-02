// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/touch/bag.cpp apps/d2d/input/touch/barter.cpp apps/d2d/input/touch/flick.cpp apps/d2d/input/touch/input.cpp apps/d2d/input/touch/layout.cpp apps/d2d/input/touch/pages.cpp
// A trade under thumbs: two whole offers over the bag on real screens, and an item put only where it's free.
#include "input/touch/bag.hpp"
#include "input/touch/barter.hpp"
#include "input/touch/layout.hpp"

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

namespace {
using namespace d2d::client::touch;

bool apart(const Box& one, const Box& other) { return one.x >= other.x + other.width - .1f || other.x >= one.x + one.width - .1f || one.y >= other.y + other.height - .1f || other.y >= one.y + one.height - .1f; }

void screen(float width, float height, float cut) {
    viewport_width = width;
    viewport_height = height;
    safe_inset = { .left = cut, .right = cut };
}

void check_screen() {
    const auto bag = barter_bag();
    const auto barter = barter_layout(bag);
    assert(bag.fits() && barter.shown() && barter.cell >= 5.4f * kMillimetre * .8f);
    const std::vector<Box> boxes{ barter.heading, barter.theirs, barter.answer, barter.accept, barter.cancel, barter.own, barter.ours, barter.told, bag.grid, bag.gold, bag.close, bag.tabs[0], bag.tabs[3] };
    for (std::size_t one = 0; one < boxes.size(); ++one) {
        const auto& box = boxes[one];
        assert(box.x >= safe_inset.left - .1f && box.x + box.width <= viewport_width - safe_inset.right + 9.3f && box.y >= 0.f && box.y + box.height <= viewport_height + .1f);
        for (std::size_t two = one + 1; two < boxes.size(); ++two) assert(apart(box, boxes[two]));
    }
    assert(barter.accept.height >= 9.f * kMillimetre && barter.cancel.height >= 9.f * kMillimetre);
    const auto middle = [&](const Box& box) { return barter_spot(barter, box.centre_x(), box.centre_y()).part; };
    assert(middle(barter.accept) == BagPart::OfferAccept && middle(barter.cancel) == BagPart::OfferCancel && middle(barter.heading) == BagPart::Barter);
    assert(middle(bag.grid) == BagPart::None && bag_spot(bag, bag.grid.centre_x(), bag.grid.centre_y()).part == BagPart::Cell);
    assert(bag_spot(bag, bag.gold.centre_x(), bag.gold.centre_y()).part == BagPart::Gold && bag_spot(bag, bag.close.centre_x(), bag.close.centre_y()).part == BagPart::Close);
    const auto last = barter.cells(barter.theirs, 9, 3, 1, 1);
    assert((barter_spot(barter, last.centre_x(), last.centre_y()) == BagSpot{ BagPart::TheirOffer, 39 }));
    const auto square = barter.cells(barter.ours, 2, 1, 1, 1);
    assert((barter_spot(barter, square.centre_x(), square.centre_y()) == BagSpot{ BagPart::Offer, 12 }));
    const auto held = barter.cells(barter.ours, 7, 2, 2, 2);
    assert((offer_cell(barter, held.centre_x(), held.centre_y(), 2, 2) == std::pair{ 7, 2 }));
    assert((offer_cell(barter, barter.ours.x + barter.ours.width, barter.ours.y, 2, 3) == std::pair{ 8, 0 }));   // whole on it
    for (const bool ours : { false, true }) {
        const auto ask = barter_ask(ours);
        assert(ask.no.height >= 7.f * kMillimetre && apart(ask.words, ask.no) && ask.yes.shown() == !ours);
        for (const auto& skill : { layout_boxes().skill(0), layout_boxes().skill(1), layout_boxes()[kAttackButton] }) assert(apart(ask.no, skill) && apart(ask.yes, skill));
    }
}
}  // namespace

int main() try {
    screen(1300.f, 600.f, 0.f);
    check_screen();
    screen(1300.f, 600.f, 44.f);
    check_screen();
    screen(1067.f, 600.f, 0.f);
    check_screen();
    screen(640.f, 480.f, 0.f);
    assert(!barter_bag().fits() && !barter_layout(barter_bag()).shown() && barter_spot({}, 10.f, 10.f).part == BagPart::None);

    for (const bool ours : { false, true }) assert(barter_ask(ours).window.x >= 0.f && barter_ask(ours).window.x + barter_ask(ours).window.width <= viewport_width);

    std::vector<OfferPlace> taken{ { 0, 0, 2, 3 }, { 2, 0, 1, 1 } };
    assert(!offer_free(taken, { 1, 2, 1, 1 }) && offer_free(taken, { 2, 1, 2, 3 }) && !offer_free(taken, { 9, 0, 2, 1 }) && !offer_free(taken, { 0, 3, 1, 2 }) && !offer_free(taken, { -1, 0, 1, 1 }));
    assert((offer_room(taken, 2, 2) == std::pair{ 3, 0 }) && (offer_room(taken, 1, 1) == std::pair{ 3, 0 }));
    taken.push_back({ 3, 0, 7, 4 });
    assert((offer_room(taken, 2, 1) == std::pair{ 0, 3 }) && (offer_room(taken, 2, 2) == std::pair{ -1, -1 }));
    std::puts("touch barter: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
