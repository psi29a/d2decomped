// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/touch/flick.cpp apps/d2d/input/touch/help.cpp apps/d2d/input/touch/input.cpp apps/d2d/input/touch/layout.cpp
// Help's names: clear of every control and of each other, with a line that ends at the control wherever it's been moved to.
#include "input/touch/flick.hpp"
#include "input/touch/help.hpp"
#include "input/touch/layout.hpp"

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <vector>

namespace {
using namespace d2d::client::touch;

bool apart(const Box& one, const Box& other) { return one.x >= other.x + other.width || other.x >= one.x + one.width || one.y >= other.y + other.height || other.y >= one.y + one.height; }
bool at_rim(float x, float y, const Box& control) { return std::abs(past_rim(control, x, y)) < 1.5f; }

void check(SecondSkills way) {
    const auto layout = layout_boxes();
    const auto notes = help_notes(layout, way);
    std::vector<HelpSize> sizes;
    for (const auto& note : notes) {
        const float name = 10.f * float(note.name.size()), line = 10.f * float(note.line.size());
        if (note.line.empty()) sizes.push_back({ name + 22.f, 28.f });
        else sizes.push_back({ std::max(name, line) + 22.f, 47.f, name + line + 36.f, 28.f });
    }
    const auto plates = help_plan(layout, notes, sizes).plates;
    assert(plates.size() == notes.size() && notes.size() >= 8);
    for (std::size_t one = 0; one < plates.size(); ++one) {
        const auto& box = plates[one].box;
        assert(box.x >= safe_inset.left && box.y >= safe_inset.top && box.x + box.width <= viewport_width - safe_inset.right && box.y + box.height <= viewport_height - safe_inset.bottom);
        assert(apart(box, help_close()) && apart(box, help_title()) && apart(box, layout.move_visual));
        assert(apart(box, round_box(layout.move_visual.centre_x(), layout.move_visual.centre_y() - 88.f, 24.f)));   // the runner on the stick's ring
        for (int button = 0; button < kButtonCount; ++button) if (layout[button].shown() && (button < kChipBag || button > kChipBind)) assert(apart(box, layout[button]));
        for (std::size_t two = one + 1; two < plates.size(); ++two) assert(apart(box, plates[two].box));
        assert(plates[one].lines.size() == notes[one].about.size() && plates[one].about.size() == notes[one].about.size());
        for (std::size_t at = 0; at < plates[one].lines.size(); ++at) assert(at_rim(plates[one].lines[at].to_x, plates[one].lines[at].to_y, plates[one].about[at]));
    }
    // The line to a skill crosses no other button, an added one that's empty least of all.
    for (std::size_t one = 0; one < plates.size(); ++one) {
        if (notes[one].name != "Aim" && notes[one].name != "Skills") continue;
        const auto& line = plates[one].lines.front();
        constexpr int kParts = 40;
        for (int part = 0; part <= kParts; ++part) {
            const float share = float(part) / float(kParts), x = std::lerp(line.from_x, line.to_x, share), y = std::lerp(line.from_y, line.to_y, share);
            for (int button = 0; button <= kAttackButton; ++button)
                if (layout[button].shown() && !(layout[button] == plates[one].about.front())) assert(past_rim(layout[button], x, y) >= 0.f);
        }
    }
    // Each skill button added is at the end of a link.
    const auto skills = std::ranges::find(notes, "Skills", &HelpNote::name);
    assert(skills != notes.end());
    for (int slot = kArcSkills; slot < kSkillButtons; ++slot)
        if (layout.skill(slot).shown()) assert(std::ranges::any_of(skills->links, [&](const HelpLine& link) { return at_rim(link.to_x, link.to_y, layout.skill(slot)); }));
}
}  // namespace

int main() try {
    struct Screen { float width, height, cut; };
    for (const auto& screen : { Screen{ 1300.f, 600.f, 0.f }, Screen{ 1300.f, 600.f, 44.f }, Screen{ 1067.f, 600.f, 0.f } }) {
        viewport_width = screen.width;
        viewport_height = screen.height;
        safe_inset = { .left = screen.cut, .right = screen.cut };
        for (const unsigned extra : { 0U, 5U, 15U })
            for (const bool moved : { false, true })
                for (const auto way : { SecondSkills::Both, SecondSkills::Flick, SecondSkills::Button }) {
                    layout_state = {};
                    layout_state.second_button = way != SecondSkills::Flick;
                    layout_state.weapon = layout_state.interact = true;
                    layout_state.extra = extra;
                    if (moved) {
                        layout_state.moved[kLife] = { -420.f, -60.f };
                        layout_state.moved[kMap] = { -330.f, 200.f };
                        layout_state.moved[kSkillFirst + 2] = { -250.f, 120.f };
                        layout_state.stick_moved = { 60.f, -60.f };
                    }
                    check(way);
                    const auto notes = help_notes(layout_boxes(), way);
                    const auto corners = std::ranges::find_if(notes, [](const HelpNote& note) { return note.name.starts_with("Chat"); });
                    assert(corners != notes.end());
                    assert(corners->about.size() == (moved ? 3U : 1U));   // the map's own line, and the menu's, left alone by it
                }
    }
    // Words no screen has room for get no plate, and the others keep theirs.
    viewport_width = 1300.f;
    safe_inset = {};
    layout_state = {};
    const auto layout = layout_boxes();
    const auto notes = help_notes(layout, SecondSkills::Both);
    std::vector<HelpSize> sizes(notes.size(), HelpSize{ 60.f, 28.f });
    sizes[2].width = 1400.f;
    const auto plan = help_plan(layout, notes, sizes);
    assert(!plan.tidy && plan.plates.size() == notes.size());
    for (std::size_t at = 0; at < notes.size(); ++at) assert(plan.plates[at].box.shown() == (at != 2));
    std::puts("touch help: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
