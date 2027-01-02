// SPDX-License-Identifier: GPL-3.0-or-later
// The screen that moves the fight's buttons: each one dragged to where the thumb wants it, kept in the touch settings.
#include "input/touch/feel.hpp"
#include "input/touch/flick.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"
#include "input/touch/settings.hpp"
#include "input/touch/sign.hpp"
#include "input/touch/ui_sound.hpp"
#include "session.hpp"
#include "session/touch_paint.hpp"

#include "common.hpp"
#include "scene.hpp"
#include "skills/pad.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {

void ClientSession::touch_set_second_skills(touch::SecondSkills way) {
    if (touch_arranging) touch_arrange_changing();
    auto& lesson = touch_settings.lesson;
    lesson.way = way;
    lesson.undo_fights = 0;                                  // chosen here: nothing to undo, nothing to ask about
    lesson.refused = 2;
    lesson.offered_back = true;
    save_touch_settings();
    touch_play_ui_click(touch::UiClick::BindSet, int(lesson.way));
}

void ClientSession::touch_open_arrange() {
    touch_shut_pages();
    touch_learn_skill = -1;
    touch_input.clear();
    touch_arranging = true;
    touch_arrange_finger = -1;
    touch_arrange_button = touch_arrange_picked = -1;
    touch_arrangements.clear();
    touch_update_layout();
    touch_bring_out();
    touch_free = touch::free_places();
}

/** What the window hides can't be touched, so it goes back by its standard place: a layout saved by an older build, or on another screen. */
void ClientSession::touch_bring_out() {
    bool any = false;
    for (int button = 0; button <= touch::kButtonCount; ++button) {
        const auto place = touch::out_from_under(button);
        if (!place) continue;
        (button == touch::kButtonCount ? touch_settings.stick_moved : touch_settings.moved[std::size_t(button)]) = *place;
        any = true;
        touch_update_layout();
    }
    if (!any) return;
    save_touch_settings();
    touch_tell("A hidden button is back", touch::Feel::Tick);
}

/** The picked button a tenth larger or smaller, if the others leave it room. */
void ClientSession::touch_resize(int steps) {
    if (touch_arrange_picked < 0) { touch_tell("Touch a button first"); return; }
    if (touch_arrange_picked == touch::kButtonCount) { touch_tell("The stick keeps its size"); return; }
    auto& size = touch_settings.sized[std::size_t(touch_arrange_picked)];
    const int before = size, after = std::clamp(size + steps, touch::kSmallest, touch::kLargest);
    if (after == before) { touch_tell(steps > 0 ? "Largest size" : "Smallest size"); return; }
    touch_arrange_changing();
    size = after;
    touch_update_layout();
    if (steps > 0 && touch::crowded_ever(touch_arrange_picked)) {
        size = before;
        touch_arrangements.pop_back();
        touch_update_layout();
        touch_tell("No room to grow");
        return;
    }
    save_touch_settings();
    touch_play_ui_click(touch::UiClick::Assignment, 400 + size);
}

skillpad::Sheet ClientSession::touch_sheet_now() const {
    const auto found = touch_sheets.find(sheet_key(character.name));
    return found == touch_sheets.end() ? skillpad::Sheet{} : found->second;
}

void ClientSession::touch_arrange_changing() { touch_arrangements.push_back({ touch_settings, touch_sheet_now() }); }

void ClientSession::touch_arrange_undo() {
    if (touch_arrangements.empty()) { touch_tell("Nothing to undo"); return; }
    const auto before = std::move(touch_arrangements.back());
    touch_arrangements.pop_back();
    if (touch_sheet_now() != before.sheet && save_touch_sheet(character.name, before.sheet)) touch_sheets.insert_or_assign(sheet_key(character.name), before.sheet);
    touch_settings = before.settings;
    touch_arrange_picked = -1;
    save_touch_settings();
    touch_play_ui_click(touch::UiClick::Assignment, 700 + int(touch_arrangements.size()));
}

/** One more skill button, at the plus sign that was touched. */
void ClientSession::touch_add_button(int extra) {
    const auto place = touch_free[std::size_t(extra)];
    if (!place) return;
    const int button = touch::kSkillFirst + touch::kArcSkills + extra;
    touch_arrange_changing();
    touch_settings.extra |= 1U << extra;
    touch_settings.sized[std::size_t(button)] = 0;
    touch_settings.moved[std::size_t(button)] = {};
    touch_update_layout();
    const auto standard = touch::layout_boxes()[button];
    touch_settings.moved[std::size_t(button)] = { place->x - standard.x, place->y - standard.y };
    touch_arrange_picked = button;
    save_touch_settings();
    touch_play_ui_click(touch::UiClick::Assignment, 600 + extra);
}

/** An added button goes, and its two skills with it: only Undo brings them back. */
void ClientSession::touch_remove_button() {
    const int extra = touch_arrange_picked - touch::kSkillFirst - touch::kArcSkills;
    if (extra < 0 || extra >= touch::kExtraSkills) { touch_tell(touch_arrange_picked < 0 ? "Touch a button first" : "This button stays"); return; }
    auto sheet = touch_sheet_now();
    for (const bool second : { false, true }) sheet.set_slot(second, touch::kArcSkills + extra, skillpad::kEmpty);
    touch_arrange_changing();
    if (sheet != touch_sheet_now()) {
        if (!save_touch_sheet(character.name, sheet)) { touch_arrangements.pop_back(); touch_tell("Could not save"); return; }
        touch_sheets.insert_or_assign(sheet_key(character.name), sheet);
    }
    touch_settings.extra &= ~(1U << extra);
    touch_arrange_picked = -1;
    save_touch_settings();
    touch_play_ui_click(touch::UiClick::Assignment, 650 + extra);
}

/** One of the window's buttons, let go. */
void ClientSession::touch_arrange_act(touch::PageSpot spot) {
    using touch::PagePart;
    switch (spot.part) {
        case PagePart::Way: touch_set_second_skills(std::array{ touch::SecondSkills::Flick, touch::SecondSkills::Both, touch::SecondSkills::Button }[std::size_t(spot.index)]); break;
        case PagePart::Smaller:
        case PagePart::Larger: if (touch_arrange_finger == -1) touch_resize(spot.part == PagePart::Larger ? 1 : -1); break;
        case PagePart::Add: if (touch_arrange_finger == -1) touch_add_button(spot.index); break;
        case PagePart::Remove: if (touch_arrange_finger == -1) touch_remove_button(); break;
        case PagePart::Undo: if (touch_arrange_finger == -1) touch_arrange_undo(); break;
        case PagePart::Standard:
            if (touch_arrange_finger != -1) break;
            touch_arrange_changing();
            touch_settings.moved = {};
            touch_settings.stick_moved = {};
            touch_settings.sized = {};
            save_touch_settings();
            touch_play_ui_click(touch::UiClick::Assignment, 500);
            break;
        case PagePart::Done:
            touch_arranging = false;
            touch_arrange_finger = -1;
            save_touch_settings();
            touch_play_ui_click(touch::UiClick::Back);
            break;
        default: break;
    }
    touch_update_layout();
    if (touch_arranging) touch_bring_out();
    if (touch_arranging) touch_free = touch::free_places();
}

namespace {
touch::PageSpot arrange_spot(const touch::ArrangeWindow& window, const touch::FreePlaces& free, float x, float y) {
    using touch::PagePart;
    for (int way = 0; way < 3; ++way) if (window.ways[std::size_t(way)].contains(x, y)) return { PagePart::Way, way };
    for (const auto& [part, box] : { std::pair{ PagePart::Smaller, window.smaller }, std::pair{ PagePart::Larger, window.larger }, std::pair{ PagePart::Remove, window.remove }, std::pair{ PagePart::Undo, window.undo }, std::pair{ PagePart::Standard, window.standard }, std::pair{ PagePart::Done, window.done } })
        if (box.contains(x, y)) return { part };
    if (!window.window.contains(x, y))
        for (std::size_t extra = 0; extra < free.size(); ++extra) if (free[extra] && touch::past_rim(*free[extra], x, y) < 0.f) return { PagePart::Add, int(extra) };
    return { window.window.contains(x, y) ? PagePart::Panel : PagePart::None };
}
}  // namespace

bool ClientSession::touch_arrange_event(std::int64_t finger, touch::Phase phase, float x, float y) {
    const auto place = [&]() -> touch::LayoutState::Offset& { return touch_arrange_button == touch::kButtonCount ? touch_settings.stick_moved : touch_settings.moved[std::size_t(touch_arrange_button)]; };
    const auto box_of = [&](const touch::Layout& layout) { return touch_arrange_button == touch::kButtonCount ? layout.move_visual : layout[touch_arrange_button]; };
    if (phase == touch::Phase::Down) {
        if (const auto spot = arrange_spot(touch::arrange_window(), touch_free, x, y); spot.part != touch::PagePart::None) {
            if (touch_press.finger == -1) touch_press = { finger, spot, true };
            return true;
        }
        if (touch_arrange_finger != -1) return true;
        const auto layout = touch::layout_boxes();
        touch_arrange_button = touch::button_at(layout, x, y);
        if (touch_arrange_button < 0 && touch::past_rim(layout.move_visual, x, y) < 0.f) touch_arrange_button = touch::kButtonCount;
        if (touch_arrange_button < 0) return true;
        touch_arrange_finger = finger;
        touch_arrange_picked = touch_arrange_button;
        touch_arrange_x = x;
        touch_arrange_y = y;
        touch_arrange_from = place();
        touch_arrange_changing();
        return true;
    }
    if (touch_press.owns(finger)) {
        touch_press.inside = arrange_spot(touch::arrange_window(), touch_free, x, y) == touch_press.spot;
        if (phase == touch::Phase::Move) return true;
        const auto press = std::exchange(touch_press, {});
        if (phase == touch::Phase::Up && press.inside) touch_arrange_act(press.spot);
        return true;
    }
    if (finger != touch_arrange_finger || touch_arrange_button < 0) return true;
    place() = { touch_arrange_from.x + x - touch_arrange_x, touch_arrange_from.y + y - touch_arrange_y };
    touch_update_layout();
    if (phase == touch::Phase::Move) return true;
    const auto layout = touch::layout_boxes();
    const bool under = touch::under_arrange(box_of(layout)), hides = touch::over_hero(box_of(layout));
    if (phase == touch::Phase::Cancel) place() = touch_arrange_from;
    else if (under || hides || touch::crowded_ever(touch_arrange_button)) {
        place() = touch_arrange_from;
        touch_tell(under ? "Not under this window" : hides ? "Too close to your hero" : "Too close to another button");
    } else {
        // What the screen's edge held back isn't kept, or the next drag would have to undo it first.
        const auto kept = box_of(layout);
        place() = {};
        touch_update_layout();
        const auto standard = box_of(touch::layout_boxes());
        place() = { kept.x - standard.x, kept.y - standard.y };
        save_touch_settings();
    }
    if (place().x == touch_arrange_from.x && place().y == touch_arrange_from.y) touch_arrangements.pop_back();   // it's where it was
    touch_update_layout();
    touch_free = touch::free_places();
    touch_arrange_finger = -1;
    touch_arrange_button = -1;
    return true;
}

void ClientSession::draw_touch_arrange(const Canvas& framebuffer, TouchPainter& paint) {
    using namespace touch_colours;
    paint.fill({ 0.f, 0.f, touch::viewport_width, touch::viewport_height }, {}, .45f);
    draw_touch_field(framebuffer, paint);
    const auto layout = touch::layout_boxes();
    const bool pluses = touch_arrange_finger == -1;          // while one is moved they'd be in its way
    for (std::size_t extra = 0; pluses && extra < touch_free.size(); ++extra) {
        if (!touch_free[extra]) continue;
        const auto& box = *touch_free[extra];
        const bool pressed = touch_press.on({ touch::PagePart::Add, int(extra) });
        const float x = std::round(box.centre_x()), y = std::round(box.centre_y()), radius = std::floor(box.width * .5f) - 1.f;
        const auto& colour = pressed ? kLit : kGold;
        paint.disc(x, y, radius, kDark, .72f);
        constexpr int kDashes = 14;
        for (int dash = 0; dash < kDashes; ++dash) {
            const float from = float(dash) / float(kDashes) * 6.2831853f, until = from + 3.7f / float(kDashes);
            paint.line(x + std::cos(from) * radius, y + std::sin(from) * radius, x + std::cos(until) * radius, y + std::sin(until) * radius, colour, false);
        }
        paint.figure(touch::round_box(x, y, std::floor(radius * .7f)), touch::Sign::Add, 4);
    }
    if (touch_arrange_picked >= 0) {
        const auto box = touch_arrange_picked == touch::kButtonCount ? layout.move_visual : layout[touch_arrange_picked];
        const auto& colour = touch_arrange_button >= 0 && (touch::crowded_ever(touch_arrange_button) || touch::over_hero(box) || touch::under_arrange(box)) ? kFoe : kSecond;
        paint.button_glow(box, colour, 1.f);
    }
    const auto window = touch::arrange_window();
    const auto& font = scene->font;
    const auto down = [&](touch::PagePart part, int index = 0) { return touch_press.on({ part, index }); };
    paint.window(window.window);
    paint.well(window.words);
    paint.words_centred(font, window.words.centre_x(), std::round(window.words.centre_y() - float(font.line_height()) * .5f), touch_free[0] || touch_free[1] || touch_free[2] || touch_free[3] ? "Drag to move, tap + to add" : "Drag to move", kLit);
    static constexpr std::array<std::string_view, 3> kWays{ "Flick", "Both", "II button" };
    const int way = touch_settings.lesson.way == touch::SecondSkills::Flick ? 0 : touch_settings.lesson.way == touch::SecondSkills::Both ? 1 : 2;
    for (int index = 0; index < 3; ++index) paint.stone_button(window.ways[std::size_t(index)], kWays[std::size_t(index)], index == way ? TouchPainter::Stone::Chosen : TouchPainter::Stone::Plain, down(touch::PagePart::Way, index));
    using Stone = TouchPainter::Stone;
    const bool sizes = touch_arrange_picked >= 0 && touch_arrange_picked < touch::kButtonCount;
    paint.stone_button(window.smaller, "Smaller", sizes ? Stone::Plain : Stone::Dead, down(touch::PagePart::Smaller));
    paint.stone_button(window.larger, "Larger", sizes ? Stone::Plain : Stone::Dead, down(touch::PagePart::Larger));
    const bool added = touch_arrange_picked >= touch::kArcSkills && touch_arrange_picked < touch::kSkillButtons;
    paint.stone_button(window.remove, "Remove", added ? Stone::Plain : Stone::Dead, down(touch::PagePart::Remove));
    paint.stone_button(window.undo, "Undo", touch_arrangements.empty() ? Stone::Dead : Stone::Plain, down(touch::PagePart::Undo));
    paint.stone_button(window.standard, "Default", Stone::Plain, down(touch::PagePart::Standard));
    paint.stone_button(window.done, "Done", Stone::Lit, down(touch::PagePart::Done));
}

}  // namespace d2d::client
