// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/touch/skill_list.cpp apps/d2d/input/touch/layout.cpp
// Skills onto buttons: the row and the buttons apart on real screens, and which one a skill let go lands on.
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/skill_list.hpp"

#include <cassert>
#include <cmath>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

int main() try {
    using namespace d2d::client::touch;
    struct Screen { float width, height; SafeInset inset; };
    const auto apart = [](const Box& one, const Box& other) { return one.x >= other.x + other.width || other.x >= one.x + one.width || one.y >= other.y + other.height || other.y >= one.y + one.height; };
    for (const auto& screen : { Screen{ 1300, 600, {} }, Screen{ 1300, 600, { 60, 0, 60, 21 } }, Screen{ 1304, 600, { 92, 0, 92, 30 } }, Screen{ 1066, 600, {} }, Screen{ 800, 600, {} }, Screen{ 640, 480, {} } })
        for (const auto& [second_button, extra] : { std::pair{ true, 0U }, std::pair{ false, 0U }, std::pair{ true, 15U }, std::pair{ false, 15U } }) {
            if (extra != 0 && screen.width < 1000.f) continue;
            viewport_width = screen.width;
            viewport_height = screen.height;
            safe_inset = screen.inset;
            layout_state = {};
            layout_state.second_button = second_button;
            layout_state.extra = extra;
            const auto fight = layout_boxes();
            const auto places = skill_places(fight);
            std::vector<SkillPlace> all{ { kAttackBind, false } };
            for (int slot = 0; slot < (extra != 0 ? kSkillButtons : kArcSkills); ++slot) { all.push_back({ slot, false }); all.push_back({ slot, true }); }
            for (const auto place : all) {
                const auto& box = places.box(place);
                assert(landing(places, box.centre_x(), box.centre_y()) == place);
                assert(box.x >= safe_inset.left && box.x + box.width <= viewport_width - safe_inset.right + .01f && box.y + box.height <= viewport_height - safe_inset.bottom + .01f);
                assert(box.width >= (place.second ? 7.f : 8.8f) * kMillimetre * layout_scale() - .5f);
                for (const auto other : all)                 // none is on another
                    assert(other == place || std::hypot(box.centre_x() - places.box(other).centre_x(), box.centre_y() - places.box(other).centre_y()) >= (box.width + places.box(other).width) * .5f - 1.f);
            }
            // Each pair the same way from the attack button as in the fight.
            for (int slot = 0; slot < kArcSkills; ++slot) {
                const auto turn = [&](const Box& box) { return std::atan2(box.centre_y() - places.attack.centre_y(), box.centre_x() - places.attack.centre_x()); };
                assert(std::abs(turn(places.first[std::size_t(slot)]) - turn(fight.skill(slot))) < .02f && std::abs(turn(places.second[std::size_t(slot)]) - turn(fight.skill(slot))) < .02f);
            }
            assert(!landing(places, viewport_width * .3f, viewport_height * .5f).shown());
            for (const auto edge : { ListPlace::Top, ListPlace::Bottom }) {
                const auto list = skill_list(edge);
                assert(list.row.width > 3 * list.step && apart(list.row, list.done) && list.row.y >= safe_inset.top && list.row.y + list.row.height <= viewport_height - safe_inset.bottom);
                if (edge == ListPlace::Top && extra != 0) continue;   // the added ones are where that row would be
                for (const auto place : all) assert(apart(list.row, places.box(place)) && apart(list.done, places.box(place)));
                if (edge == ListPlace::Bottom) for (const auto place : all) assert(apart(list.words, places.box(place)) && (extra == 0 || apart(list.undo, places.box(place))));
                assert(apart(list.reach, list.walk) || edge == ListPlace::Top);
                if (edge == ListPlace::Bottom && viewport_height > 500.f) {   // room for the stick's ring in it, and Undo beside it
                    assert(list.walk.width >= 2.f * kStickOuter && list.walk.height >= 2.f * kStickOuter && list.walk.y + list.walk.height <= list.row.y);
                    if (viewport_width > 1000.f) assert(apart(list.undo, list.walk));
                }
                if (edge == ListPlace::Bottom) {              // beside and under the row is the row's, and no button's
                    assert(list.reach.contains(1.f, viewport_height - 1.f) && list.reach.contains(list.row.x + 1.f, list.row.y + 1.f));
                    for (const auto one : all) assert(apart(list.reach, places.box(one)));
                }
                assert(list.end(3) == 0.f && list.end(40) > 0.f);
                const auto last = list.square(39, list.end(40));
                assert(std::abs(last.x + last.width + list.lead - list.row.x - list.row.width) < 2.f);
                assert(list.words.x >= safe_inset.left && apart(list.words, list.undo) && list.undo.x + list.undo.width <= viewport_width);
            }
            // The card is whole on the screen, and never under the finger.
            for (float x = 10.f; x < viewport_width; x += 40.f)
                for (float y = 10.f; y < viewport_height; y += 40.f) {
                    const auto card = skill_card(x, y);
                    assert(card.x >= 0.f && card.y >= 0.f && card.x + card.width <= viewport_width && card.y + card.height <= viewport_height);
                    if (viewport_width > 1000.f) assert(!card.contains(x, y));
                }
        }
    // Wherever the player has put a button, both of its places can be seen and reached while the list is open.
    for (const auto& screen : { Screen{ 1300, 600, { 60, 0, 60, 21 } }, Screen{ 1300, 600, {} }, Screen{ 1066, 600, {} } }) {
        viewport_width = screen.width;
        viewport_height = screen.height;
        safe_inset = screen.inset;
        for (const unsigned extra : { 0U, 15U })
            for (int button = -1; button < kSkillButtons; ++button) {
                if (button >= kArcSkills && extra == 0) continue;
                const auto index = std::size_t(button < 0 ? kAttackButton : kSkillFirst + button);
                for (float x = 0.f; x < 1.f; x += .11f)
                    for (float y = 0.f; y <= 1.f; y += .125f) {
                        layout_state = {};
                        layout_state.extra = extra;
                        const auto from = layout_boxes()[int(index)];
                        layout_state.moved[index] = { x * viewport_width - from.x, y * (viewport_height - from.height) - from.y };
                        const auto places = skill_places();
                        const auto list = skill_list();
                        std::vector<SkillPlace> all{ { kAttackBind, false } };
                        for (int slot = 0; slot < (extra != 0 ? kSkillButtons : kArcSkills); ++slot) { all.push_back({ slot, false }); all.push_back({ slot, true }); }
                        for (const auto place : all) {
                            const auto& box = places.box(place);
                            assert(landing(places, box.centre_x(), box.centre_y()) == place);
                            assert(box.x >= -.01f && box.y >= -.01f && box.x + box.width <= viewport_width + .01f && box.y + box.height <= viewport_height + .01f);
                            for (const auto other : all)
                                assert(other == place || std::hypot(box.centre_x() - places.box(other).centre_x(), box.centre_y() - places.box(other).centre_y()) >= (box.width + places.box(other).width) * .5f - 1.f);
                            for (const auto& over : { list.reach, list.done, list.words, list.undo }) assert(!over.contains(box.centre_x(), box.centre_y()));
                        }
                    }
            }
    }
    // Under the row, it comes up beside it, and the others stay where they are.
    viewport_width = 1300;
    viewport_height = 600;
    safe_inset = {};
    layout_state = {};
    const auto standard = skill_places();
    const auto fight = layout_boxes();
    layout_state.moved[std::size_t(kSkillFirst)] = { 300.f - fight.skill(0).x, 520.f - fight.skill(0).y };
    const auto now = skill_places();
    assert(std::abs(now.first[0].centre_x() - 330.f) < 160.f && now.first[0].y + now.first[0].height <= skill_list().reach.y);
    for (std::size_t slot = 1; slot < std::size_t(kArcSkills); ++slot) assert(now.first[slot].x == standard.first[slot].x && now.second[slot].y == standard.second[slot].y);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_skill_list: %s\n", error.what());
    return 1;
}
