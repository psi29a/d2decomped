// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/touch/flick.cpp apps/d2d/input/touch/input.cpp apps/d2d/input/touch/layout.cpp apps/d2d/input/touch/pages.cpp
// The half-screen panel's pages: their parts on real screens, what a touch lands on, and a button that waits to be let go.
#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>

namespace {
using namespace d2d::client::touch;

bool apart(const Box& one, const Box& other) {
    constexpr float kTouching = .02f;
    return one.x >= other.x + other.width - kTouching || other.x >= one.x + one.width - kTouching || one.y >= other.y + other.height - kTouching || other.y >= one.y + one.height - kTouching;
}
/** What others lie on by design. */
bool ground(PagePart part) { return part == PagePart::Panel || part == PagePart::Member; }

void check(Page page) {
    const auto layout = page_layout(page);
    assert(layout.fits());
    for (const auto& one : layout.parts) {                   // the X answers up to the glass's corner, the skills' row runs into the rim
        if (one.spot.part != PagePart::Panel) assert(one.box.x >= 0.f && one.box.x + one.box.width <= viewport_width - (one.spot.part == PagePart::Close || one.spot.part == PagePart::Tab ? 0.f : safe_inset.right) + .01f && one.box.y >= 0.f && one.box.y + one.box.height <= viewport_height + .01f);
        assert((ground(one.spot.part) || layout.spot(one.box.centre_x(), one.box.centre_y()) == one.spot));
        for (const auto& other : layout.parts)
            if (!(one.spot == other.spot) && !ground(one.spot.part) && !ground(other.spot.part)) assert(apart(one.box, other.box));
    }
}
}  // namespace

int main() try {
    struct Screen { float width, high; SafeInset inset; };
    for (const auto& screen : { Screen{ 1300, 600, {} }, Screen{ 1300, 600, { 60, 0, 60, 21 } }, Screen{ 1304, 600, { 92, 0, 92, 30 } }, Screen{ 1066, 600, {} }, Screen{ 800, 600, {} }, Screen{ 640, 480, {} } }) {
        viewport_width = screen.width;
        viewport_height = screen.high;
        safe_inset = screen.inset;
        for (const Page page : { Page::Skills, Page::Stats, Page::More, Page::Quests, Page::Waypoint, Page::Party }) check(page);
        if (screen.width > 1000.f) assert(page_layout(Page::Stats).frame.panel.x >= viewport_width * .34f && page_layout(Page::Stats).box(PagePart::Globe).shown());
        // More's nine and the tabs are a thumb's; the skills' row ends in one cut short: there's more.
        const auto more = page_layout(Page::More);
        assert(more.box(PagePart::Entry, int(MoreEntry::SaveExit)).shown() && more.frame.close.shown());
        if (viewport_height > 500.f) assert(more.frame.tabs[0].height >= 74.f * more.frame.scale && more.frame.close.width >= 74.f * more.frame.scale);
        // What an NPC says, whole on the screen, its button under its words.
        const auto speech = speech_window();
        assert(speech.window.x >= safe_inset.left && speech.window.y >= 0.f && speech.window.x + speech.window.width <= viewport_width && speech.window.y + speech.window.height <= viewport_height);
        assert(speech.words.height > 180.f && apart(speech.words, speech.skip) && apart(speech.name, speech.words) && speech.skip.y + speech.skip.height <= speech.window.y + speech.window.height);
        // The game's tree is never made smaller: its icons are 48 x 48 and its three tabs stand at the right.
        const auto tree = page_layout(Page::Skills).box(PagePart::Tree);
        assert(tree.width >= 317.f && tree.height >= 431.f);
        for (const bool over_page : { true, false }) {
            const auto ask = ask_window(over_page);
            assert(ask.window.x >= 0.f && ask.window.y >= 0.f && ask.window.y + ask.window.height <= viewport_height && apart(ask.yes, ask.no) && ask.yes.x < ask.no.x);
        }
        for (const int choices : { 1, 2, 4, 5, 6, 9, 12 }) {  // an NPC's menu, however long, on the screen and none over another
            const auto talk = talk_window(choices, 1);
            assert(int(talk.choices.size()) == choices && talk.window.x >= 0.f && talk.window.y >= 0.f && talk.window.x + talk.window.width <= viewport_width && talk.window.y + talk.window.height <= viewport_height + .01f);
            for (std::size_t one = 0; one < talk.choices.size(); ++one)
                for (std::size_t two = one + 1; two < talk.choices.size(); ++two) assert(apart(talk.choices[one], talk.choices[two]));
        }
        const auto arrange = arrange_window();
        assert(arrange.window.x >= 0.f && arrange.window.y >= 0.f && arrange.window.y + arrange.window.height <= viewport_height && apart(arrange.smaller, arrange.larger) && apart(arrange.ways[0], arrange.ways[1]));
        assert(apart(arrange.larger, arrange.remove) && apart(arrange.remove, arrange.done) && apart(arrange.undo, arrange.standard) && apart(arrange.standard, arrange.done));
        if (viewport_width > 1000.f) assert(talk_window(5, 1).window.height <= viewport_height * .8f && talk_window(5, 1).choices[0].height >= 9.f * kMillimetre);
        const auto go_on = death_button();
        assert(go_on.x >= 0.f && go_on.y >= viewport_height * .6f && go_on.y + go_on.height <= viewport_height && go_on.height >= 9.f * kMillimetre);
        const auto chat = chat_line();
        assert(chat.window.x >= 0.f && chat.window.x + chat.window.width <= viewport_width && chat.window.y + chat.window.height < viewport_height * .3f && apart(chat.say, chat.send) && chat.say.width > 150.f);
    }
    // A cut at one side only, or a deep foot: both windows stay clear of it.
    for (const auto& [width, high, inset] : { Screen{ 640, 480, { 96, 0, 0, 0 } }, Screen{ 640, 480, { 0, 0, 96, 0 } }, Screen{ 640, 480, { 96, 96, 96, 96 } } }) {
        viewport_width = width;
        viewport_height = high;
        safe_inset = inset;
        for (const auto& window : { talk_window(5, 1).window, speech_window().window }) {
            assert(window.x >= safe_inset.left && window.x + window.width <= viewport_width - safe_inset.right);
            assert(window.y >= safe_inset.top && window.y + window.height <= viewport_height - safe_inset.bottom);
        }
    }
    // A button does its work where it was pressed, and nothing once the finger has slid off or is another.
    PagePress press{ 4, { PagePart::Apply }, true };
    assert(press.on({ PagePart::Apply }) && !press.on({ PagePart::Reset }) && press.owns(4) && !press.owns(5));
    press.inside = false;
    assert(!press.on({ PagePart::Apply }) && press.owns(4));
    assert(!PagePress{}.owns(-1) && !PagePress{}.on({}));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_pages: %s\n", error.what());
    return 1;
}
