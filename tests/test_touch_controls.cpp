// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/touch/controls.cpp apps/d2d/input/touch/flick.cpp apps/d2d/input/touch/input.cpp apps/d2d/input/touch/layout.cpp
// Configure Controls under a finger: its parts large enough on real screens, clear of each other and of Map and Back.
#include "input/touch/controls.hpp"
#include "input/touch/layout.hpp"

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <vector>

namespace {
using namespace d2d::client::touch;

bool apart(const Box& one, const Box& other) { return one.x >= other.x + other.width || other.x >= one.x + one.width || one.y >= other.y + other.height || other.y >= one.y + one.height; }

void check(const std::vector<Box>& boxes, float least) {
    const auto chrome = layout_boxes();
    for (std::size_t one = 0; one < boxes.size(); ++one) {
        const auto& box = boxes[one];
        assert(box.x >= safe_inset.left && box.x + box.width <= viewport_width - safe_inset.right && box.y >= 0.f && box.y + box.height <= viewport_height + .1f);
        assert(box.height >= least && box.width >= 90.f && apart(box, chrome[kMenu]) && apart(box, chrome[kMap]));
        for (std::size_t two = one + 1; two < boxes.size(); ++two) assert(apart(box, boxes[two]));
    }
}
}  // namespace

int main() try {
    struct Screen { float width, height, cut; };
    for (const auto& screen : { Screen{ 1300.f, 600.f, 0.f }, Screen{ 1300.f, 600.f, 44.f }, Screen{ 1067.f, 600.f, 0.f }, Screen{ 800.f, 600.f, 0.f }, Screen{ 640.f, 480.f, 0.f } }) {
        viewport_width = screen.width;
        viewport_height = screen.height;
        band_width = screen.width < 800.f ? 640.f : 800.f;
        safe_inset = { .left = screen.cut, .right = screen.cut };
        const float share = screen.height / 600.f;
        for (const int tabs : { 2, 3 }) {
            const auto places = controls_places(tabs);
            std::vector<Box> links(places.tabs.begin(), places.tabs.begin() + tabs);
            auto list = links;
            links.insert(links.end(), places.links.begin(), places.links.end());
            check(links, 74.f * share);
            for (int line = 0; line < ControlsPlaces::kLines; ++line) {
                for (const int column : { 0, 1 }) {
                    const auto key = places.key(line, column);
                    list.push_back(key);
                    assert((places.spot(key.centre_x(), key.centre_y(), true) == ControlsSpot{ ControlsPart::Line, line, column }));
                    assert((places.spot(key.x + 1.f, key.y - 5.f * share, true) == ControlsSpot{ ControlsPart::Line, line, column }));   // the line's edge too
                }
                const auto both = places.key(line, 0, true);
                assert(both.x == places.key(line, 0).x && both.x + both.width >= places.key(line, 1).x + places.key(line, 1).width - .1f);
                assert((places.spot(places.lines[std::size_t(line)].x + 10.f, both.centre_y(), true) == ControlsSpot{ ControlsPart::Line, line, -1 }));
            }
            list.insert(list.end(), places.foot.begin(), places.foot.end());
            check(list, 59.f * share);
            assert(places.pitch >= 74.f * share);
            for (int tab = 0; tab < tabs; ++tab) assert((places.spot(places.tabs[std::size_t(tab)].centre_x(), places.tabs[0].centre_y(), false) == ControlsSpot{ ControlsPart::Tab, tab }));
            for (int link = 0; link < 3; ++link) assert((places.spot(places.links[std::size_t(link)].centre_x(), places.links[std::size_t(link)].centre_y(), false) == ControlsSpot{ ControlsPart::Link, link }));
            for (int foot = 0; foot < 3; ++foot) assert((places.spot(places.foot[std::size_t(foot)].centre_x(), places.foot[0].centre_y(), true) == ControlsSpot{ ControlsPart::Foot, foot }));
            assert(places.first_at(places.bar.y, 40) == 0 && places.first_at(places.bar.y + places.bar.height, 40) == 35 && places.first_at(places.bar.centre_y(), 40) == 18);
            assert(places.first_at(places.bar.y + places.bar.height, 3) == 0);
        }
    }
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_controls: %s\n", error.what());
    return 1;
}
