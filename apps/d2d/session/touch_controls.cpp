// SPDX-License-Identifier: GPL-3.0-or-later
// Configure Controls under thumbs: what the touch controls lead to, then the controller's and the keyboard's lists, large.
// controls.hpp has the lists and what's done to them; it's drawn so until a mouse or a controller takes the screen over.
#include "input/pad_glyph.hpp"
#include "input/touch/controls.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/menus.hpp"
#include "input/touch/pages.hpp"
#include "input/touch/sign.hpp"
#include "input/touch/ui_sound.hpp"
#include "panels/controls.hpp"
#include "panels/pad_prompt.hpp"
#include "session.hpp"
#include "session/touch_paint.hpp"

#include "common.hpp"
#include "scene.hpp"
#include "skills/pad.hpp"
#include "ui.hpp"

#include <font.hpp>

#include <SDL3/SDL.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <utility>

namespace d2d::client {
namespace {

using touch::ControlsLink;
using touch::ControlsPart;
using touch::ControlsPlaces;
using touch::ControlsSpot;
using touch::ControlsTab;

constexpr std::array kFootButtons{ 1, 0, 2 };                // Default, Cancel, Accept: ControlsUI::button_texts' places

constexpr float kLarger = 1.3f, kAskLarger = 1.25f;          // what stands alone on the screen has the room
constexpr float kSmallLarger = 1.45f;                         // the game's small letters under a button's name

int last_first(int rows) { return std::max(rows - ControlsPlaces::kLines, 0); }

}  // namespace

auto ClientSession::touch_controls_places() const -> touch::ControlsPlaces { return touch::controls_places(controls.pad_extra ? 3 : 2); }

/** The tab at a place from the left. */
auto ClientSession::touch_controls_tab(int place) const -> touch::ControlsTab {
    return place == 0 ? ControlsTab::Touch : place == 1 && controls.pad_extra ? ControlsTab::Pad : ControlsTab::Keys;
}

/** Each frame it's open: a finger has it, until a mouse or a controller moves over it. What's asked for may come from either. */
void ClientSession::drive_touch_controls(const Mouse& mouse) {
    auto& own = touch_controls;
    const bool moved = std::exchange(own.mouse_x, mouse.x) != mouse.x || std::exchange(own.mouse_y, mouse.y) != mouse.y;
    if (controls.editing) own.asked_ms = wall_ms;            // the button given brings the controller's cursor to the list: that isn't a move
    if (!touch_enabled) controls.by_touch = false;
    else if (touch::touch_interface_visible(touch_enabled, last_device)) touch_take_controls();
    else if (wall_ms - own.asked_ms > 500 && (moved || mouse.press_this_frame)) controls.by_touch = false;
}

/** On the tab used last. */
void ClientSession::touch_take_controls() {
    if (std::exchange(controls.by_touch, true)) return;
    auto& own = touch_controls;
    own.press = {};
    own.slide.clear();
    own.first = 0;
    if (own.tab == ControlsTab::Pad && !controls.pad_extra) own.tab = ControlsTab::Touch;
    controls.turn_page(own.tab == ControlsTab::Pad);
}

/** A finger while it's up. False for one on Back or Map, which do as they do beside Options. */
bool ClientSession::touch_controls_event(std::int64_t finger, touch::Phase phase, float x, float y) {
    touch_take_controls();
    auto& own = touch_controls;
    const auto places = touch_controls_places();
    const auto ask = touch::ask_window(true, kAskLarger);
    const bool list_up = own.tab != ControlsTab::Touch;
    const auto rows = controls.lines();
    const auto under = [&]() -> ControlsSpot {
        if (controls.editing) return ask.yes.contains(x, y) ? ControlsSpot{ ControlsPart::Foot, 0, 1 } : ask.no.contains(x, y) ? ControlsSpot{ ControlsPart::Foot, 1, 1 } : ControlsSpot{};
        auto spot = places.spot(x, y, list_up);
        if (spot.part == ControlsPart::Line) spot.index += own.first;
        return spot;
    };
    if (phase == touch::Phase::Down) {
        if (own.press.finger != -1) return true;
        const auto chrome = touch::layout_boxes();
        for (const int corner : { int(touch::kMenu), int(touch::kMap) })
            if (!controls.editing && touch::past_rim(chrome[corner], x, y) < touch::kButtonReach) return false;
        own.press = { finger, under(), true };
        if (own.press.spot.part == ControlsPart::Line) own.slide.press(y, own.first);
        if (own.press.spot.part == ControlsPart::Bar) own.first = places.first_at(y, int(rows.size()));
        return true;
    }
    if (!own.press.owns(finger)) return true;
    if (own.press.spot.part == ControlsPart::Bar) own.first = places.first_at(y, int(rows.size()));
    if (own.slide.held()) own.first = own.slide.slide(y, places.pitch, last_first(int(rows.size())));
    own.press.inside = under() == own.press.spot;
    if (phase != touch::Phase::Up && phase != touch::Phase::Cancel) return true;
    const bool tapped = !own.slide.held() || own.slide.release();
    const auto press = std::exchange(own.press, {});
    if (phase == touch::Phase::Cancel || !press.inside || !tapped) return true;
    const auto& [part, index, column] = press.spot;
    if (controls.editing) {
        if (part != ControlsPart::Foot || column != 1) return true;
        if (index == 0) controls.clear_selected();
        controls.editing = false;
    } else if (part == ControlsPart::Tab) {
        own.tab = touch_controls_tab(index);
        own.first = 0;
        controls.turn_page(own.tab == ControlsTab::Pad);
    } else if (part == ControlsPart::Link) {                 // as from More: what wasn't accepted goes, as with Back
        controls.open = false;
        if (index == int(ControlsLink::Layout)) touch_open_arrange();
        else if (index == int(ControlsLink::Skills)) touch_open_list(skillpad::kUnset);
        else toggle_help();
    } else if (part == ControlsPart::Foot) controls.asked_button = kFootButtons[std::size_t(index)];
    else if (part == ControlsPart::Line && std::size_t(index) < rows.size()) {
        const int row = rows[std::size_t(index)];
        if (column < 0) return true;                         // its name: a list's box is what's pressed
        controls.pick(row, controls.line(*scene, row).single || column == 0 ? 1 : 0, wall_ms);
    } else return true;
    touch_play_ui_click(touch::UiClick::Bind, int(part) * 1000 + index * 2 + std::max(column, 0));
    return true;
}

auto ClientSession::touch_controls_named(std::string_view name, int index) const -> touch::Box {
    const auto places = touch_controls_places();
    const auto ask = touch::ask_window(true, kAskLarger);
    const auto box_of = [&](const auto& boxes) { return std::size_t(index) < boxes.size() ? boxes[std::size_t(index)] : touch::Box{}; };
    return name == "tab" ? box_of(places.tabs) : name == "link" ? box_of(places.links) : name == "foot" ? box_of(places.foot)
         : name == "key" ? places.key(index / 2, index % 2) : name == "bar" ? places.bar
         : name == "clear" && controls.editing ? ask.yes : name == "keep" && controls.editing ? ask.no : touch::Box{};
}

void ClientSession::draw_touch_controls(const Canvas& framebuffer) {
    using namespace touch_colours;
    using Stone = TouchPainter::Stone;
    touch_update_layout();
    const auto places = touch_controls_places();
    const auto chrome = touch::layout_boxes();
    const auto& own = touch_controls;
    const auto& font = scene->font;
    TouchPainter paint(framebuffer, *scene);
    paint.letters = kLarger;
    const auto part_pressed = [&](ControlsPart part, int index, int column = 0) { return !controls.editing && own.press.on({ part, index, column }); };
    const auto middle_of = [](const touch::Box& box, const d2d::font::Font& with) { return std::round(box.centre_y() - float(with.line_height()) * .5f); };
    const touch::Box screen{ 0.f, 0.f, touch::viewport_width, touch::viewport_height };
    paint.fill(screen, {}, .72f);
    constexpr std::string_view kHeading = "Configure Controls";
    paint.heading(places.title, kHeading, kLit, kLarger);
    for (const auto& [corner, sign] : { std::pair{ int(touch::kMenu), touch::Sign::Back }, std::pair{ int(touch::kMap), touch::Sign::Map } }) {
        const auto& shown = sign;
        paint.round_button(chrome[corner], touch_pressed(corner) ? touch_colours::kSecond : touch_colours::kEdgeGold, [&](const touch::Box& inside) { paint.action(inside, shown); });
    }
    static constexpr std::array<std::string_view, 3> kTabs{ "Touch", "Controller", "Keyboard" };
    for (int tab = 0; tab < places.tab_count; ++tab) {
        const auto which = touch_controls_tab(tab);
        const auto& box = places.tabs[std::size_t(tab)];
        paint.stone_button(box, kTabs[std::size_t(which)], which == own.tab ? Stone::Chosen : Stone::Plain, part_pressed(ControlsPart::Tab, tab), "Controller");
        if (which == own.tab) paint.outline(box, kSecond, 2);
    }
    if (own.tab == ControlsTab::Touch) {
        struct Link { std::string_view name, words; touch::Sign sign; };
        static constexpr std::array<Link, std::size_t(ControlsLink::Count)> kLinks{ {
            { "Layout", "Move and resize the buttons", touch::Sign::Layout }, { "Assign Skills", "Choose the skill on each button", touch::Sign::Skills },
            { "Help", "See what each button does", touch::Sign::Help } } };
        for (std::size_t link = 0; link < kLinks.size(); ++link) {
            const auto& box = places.links[link];
            const bool pressed = part_pressed(ControlsPart::Link, int(link));
            const float down = pressed ? 1.f : 0.f, side = std::round(box.height * .62f), left = std::round(box.x + box.height * .22f) + down;
            paint.stone_button(box, {}, Stone::Plain, pressed);
            paint.figure({ left, std::round(box.centre_y() - side * .5f) + down, side, side }, kLinks[link].sign, 4);
            const float words = left + side + std::round(box.height * .24f), room = box.x + box.width - words - 12.f;
            paint.heading({ words, box.y + box.height * .12f + down, room, box.height * .44f }, kLinks[link].name, kPlain, kLarger, true);
            const float wide = float(font.measure(kLinks[link].words)), larger = std::min(kSmallLarger, room / wide);
            paint.words_larger(font, words + wide * larger * .5f, std::round(box.y + box.height * .69f - float(font.line_height()) * larger * .5f) + down, kLinks[link].words, kLit, larger);
        }
        return;
    }
    // Over the list, the columns' names, or for a while what a key was refused for.
    const touch::Box heads{ places.list.x, places.tabs[0].y + places.tabs[0].height, places.list.width, places.list.y - places.tabs[0].y - places.tabs[0].height };
    if (const auto told = controls.told(*scene, wall_ms); !told.empty() && !controls.editing) paint.words_centred(font, heads.centre_x(), middle_of(heads, font), told, kLess);
    else {
        static_cast<void>(paint.words(font, places.list.x + 16.f, middle_of(heads, font), string_id(*scene, 0xf51), touch_colours::kTitle));
        for (const int column : { 0, 1 }) paint.words_centred(font, places.key(0, column).centre_x(), middle_of(heads, font), string_id(*scene, std::uint16_t(0xf52 + column)), touch_colours::kTitle);
    }
    const auto rows = controls.lines();
    const auto key_box = [&](const touch::Box& box, const std::string& words, bool set, bool pressed) {
        paint.well(box);
        if (pressed) paint.outline(box, kSecond, 2);
        if (pad::plain(controls.family, words) != words) {
            constexpr float kPicture = 1.75f;                 // the button's picture is a prompt's, for the end of a line
            const int width = prompt_width(*scene, words), height = prompt_height(), left = int(box.x), top = int(box.y);
            draw_enlarged(framebuffer, { left, top, width, height }, int(std::lround(box.centre_x() - float(width) * kPicture * .5f)), int(std::lround(box.centre_y() - float(height) * kPicture * .5f)), kPicture,
                          [&](const Canvas& canvas) { static_cast<void>(draw_prompt(canvas, *scene, left, top, words)); });   // its end isn't needed
            return;
        }
        const auto& face = paint.largest(words, box.width - 12.f, box.height - 14.f);
        paint.words_centred(face, box.centre_x(), middle_of(box, face), words, set ? kLit : kOld);
    };
    for (int place = 0; place < ControlsPlaces::kLines && std::size_t(own.first + place) < rows.size(); ++place) {
        const auto& box = places.lines[std::size_t(place)];
        const auto line = controls.line(*scene, rows[std::size_t(own.first + place)]);
        const float room = places.key(place, 0).x - box.x - 28.f;
        const auto& face = paint.largest(line.name, room, box.height);
        static_cast<void>(paint.words(face, box.x + 16.f, middle_of(box, face), line.name, kPlain));
        if (line.single) key_box(places.key(place, 0, true), line.words[0], true, part_pressed(ControlsPart::Line, own.first + place, 0) || part_pressed(ControlsPart::Line, own.first + place, 1));
        else for (const int column : { 0, 1 }) key_box(places.key(place, column), line.words[std::size_t(column)], line.set[std::size_t(column)], part_pressed(ControlsPart::Line, own.first + place, column));
        if (place > 0) paint.fill({ box.x + 8.f, box.y - 2.f, box.width - 16.f, 1.f }, kDimGold, .5f);
    }
    if (const int count = int(rows.size()); count > ControlsPlaces::kLines) {
        const touch::Box trough{ places.bar.x + 8.f, places.bar.y, 6.f, places.bar.height };
        paint.fill(trough, kDark, .8f);
        paint.fill({ trough.x, trough.y + trough.height * float(own.first) / float(count), trough.width, trough.height * float(ControlsPlaces::kLines) / float(count) }, kGold);
    }
    const auto texts = controls.button_texts(*scene);
    for (std::size_t button = 0; button < kFootButtons.size(); ++button)
        paint.stone_button(places.foot[button], texts[std::size_t(kFootButtons[button])], kFootButtons[button] == 2 ? Stone::Lit : Stone::Plain, part_pressed(ControlsPart::Foot, int(button)), "Default");
    if (!controls.editing) return;
    paint.fill(screen, {}, .6f);
    const auto told = controls.told(*scene, wall_ms);
    const auto name = controls.line(*scene, controls.sel).name;
    draw_touch_ask(paint, touch::ask_window(true, kAskLarger), { name, !told.empty() ? std::string_view(told) : controls.pad_page ? "Press a button" : "Press a key or a button", "Clear", "Cancel" }, false);
}

}  // namespace d2d::client
