// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/touch/flick.cpp apps/d2d/input/touch/input.cpp apps/d2d/input/touch/layout.cpp apps/d2d/input/touch/menus.cpp
// The menus outside a game under a finger: large enough, on the screen, clear of each other and of the phone's keyboard.
#include "input/touch/layout.hpp"
#include "input/touch/menus.hpp"

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <initializer_list>
#include <utility>
#include <vector>

namespace {
using namespace d2d::client::touch;

constexpr float kLeastHigh = 70.f;                           // 8.4 mm on the S24 Ultra

bool apart(const Box& one, const Box& other) { return one.x >= other.x + other.width || other.x >= one.x + one.width || one.y >= other.y + other.height || other.y >= one.y + one.height; }

void check(const MenuView& view, const std::vector<Box>& boxes, float foot = kMenuHigh, float least = kLeastHigh) {
    for (std::size_t one = 0; one < boxes.size(); ++one) {
        const auto& box = boxes[one];
        assert(box.x >= view.inset_left && box.x + box.width <= view.width - view.inset_right && box.y >= 0.f && box.y + box.height <= foot);
        assert(box.height >= least && box.width >= 95.f);
        for (std::size_t two = one + 1; two < boxes.size(); ++two) assert(apart(box, boxes[two]));
    }
}
}  // namespace

int main() try {
    for (const auto& view : { MenuView{ 1300 }, MenuView{ 1300, 60, 60 }, MenuView{ 1066 }, MenuView{ 960 }, MenuView{ 800 } }) {
        const auto roster = roster_places(view);
        std::vector<Box> under{ roster.exit, roster.remove, roster.convert, roster.create, roster.ok };
        for (std::size_t at = 1; at < under.size(); ++at) assert(under[at].x > under[at - 1].x + under[at - 1].width && under[at].height >= 120.f);   // two between Delete and OK
        for (std::size_t at = 0; at < roster.slot.size(); ++at) {
            const auto& slot = roster.slot[at];
            under.push_back(slot);
            assert(roster.slot_at(slot.centre_x(), slot.centre_y()) == int(at) && apart(slot, roster.name) && roster.list().contains(slot.centre_x(), slot.centre_y()));
            assert(slot.x >= roster.left && slot.x + slot.width <= roster.right);
        }
        check(view, under);
        assert(roster.slot_at(roster.ok.centre_x(), roster.ok.centre_y()) == -1);
        const auto ask = ask_places(view);
        check(view, { ask.no, ask.yes });
        check(view, { ask.alone, ask.words });
        assert(ask.no.x < ask.yes.x);
        for (const auto& [column, count] : { std::pair{ difficulty_places(view), 3 }, std::pair{ cinematics_places(view), 7 } }) {
            std::vector<Box> boxes(column.entry.begin(), column.entry.begin() + count);
            check(view, boxes);
            assert(apart(column.heading, boxes.front()) && boxes.back().y + boxes.back().height <= column.window.y + column.window.height);
        }
        const auto tcpip = tcpip_places(view);
        check(view, { tcpip.host, tcpip.join, exit_place(view) });
        check(view, { ending_place(view) });
        for (const float keyboard : { 600.f, 240.f, 171.f, 130.f }) {   // none, the drawn one, a very high one, and beyond
            const auto places = typing_places(view, keyboard);
            check(view, { places.exit, places.ok, places.field, places.first, places.second }, keyboard, keyboard > 170.f ? kLeastHigh : 45.f);
            if (keyboard > 180.f) assert(places.field.y == typing_places(view).field.y && places.second.height == typing_places(view).second.height);   // nothing moves as an ordinary one opens
        }
    }
    const auto phone = roster_places({ 1300 }), old = roster_places({ 800 });
    assert(phone.left == 34.f && phone.right == 1101.f && phone.slot[0].width == 521.f && phone.exit.width == 260.f && old.left == 34.f && old.right == 601.f);   // at 800 it is the old window
    ListSlide slide;
    slide.press(300.f, 1);
    assert(slide.held());
    int first = slide.slide(306.f, 88.f, 4);
    bool tapped = slide.release();
    assert(first == 1 && tapped && !slide.held());           // a tap
    slide.press(300.f, 1);
    for (const auto& [height, row] : { std::pair{ 200.f, 2 }, std::pair{ -400.f, 4 }, std::pair{ 590.f, 0 }, std::pair{ 300.f, 1 } }) {
        first = slide.slide(height, 88.f, 4);
        assert(first == row);
    }
    tapped = slide.release();
    assert(!tapped);                                         // back where it began, it still isn't a tap
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_menus: %s\n", error.what());
    return 1;
}
