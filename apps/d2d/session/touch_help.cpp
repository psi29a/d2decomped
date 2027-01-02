// SPDX-License-Identifier: GPL-3.0-or-later
// The Help screen by touch: over the game's darkened field and its real buttons, each with its name. Where the names go is help.cpp's.
#include "input/touch/help.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"
#include "input/touch/ui_sound.hpp"
#include "session.hpp"
#include "session/touch_paint.hpp"

#include "common.hpp"
#include "scene.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <utility>
#include <vector>

namespace d2d::client {

bool ClientSession::touch_helping() const {
    return help.open && scene && have_world && !controls.open && !game_menu.open && touch::touch_interface_visible(touch_enabled, last_device);
}

/** Only Close does anything: the buttons are there to be read about. */
bool ClientSession::touch_help_event(std::int64_t finger, touch::Phase phase, float x, float y) {
    const bool inside = touch::help_close().contains(x, y);
    if (phase == touch::Phase::Down) {
        if (touch_help.finger == -1) touch_help = { finger, { touch::PagePart::Close }, inside };
        return true;
    }
    if (!touch_help.owns(finger)) return true;
    const bool began_on = touch_help.spot.part == touch::PagePart::Close && touch_help.inside;
    if (phase == touch::Phase::Move) { touch_help.inside = began_on && inside; return true; }
    touch_help = {};
    if (phase == touch::Phase::Up && began_on && inside) {
        toggle_help();
        touch_play_ui_click(touch::UiClick::Back, 5);
    }
    return true;
}

void ClientSession::draw_touch_help(const Canvas& framebuffer, TouchPainter& paint) {
    using namespace touch_colours;
    paint.fill({ 0.f, 0.f, touch::viewport_width, touch::viewport_height }, {}, .55f);
    const auto& font = scene->font;
    const auto layout = touch::layout_boxes();
    const auto notes = touch::help_notes(layout, touch_settings.lesson.way);
    constexpr float kAside = 11.f, kBetween = 14.f;
    const float line_high = float(font.line_height()) + 3.f;
    auto& shown = touch_help_shown;
    if (shown.plates.size() != notes.size() || shown.way != touch_settings.lesson.way || shown.layout.buttons != layout.buttons || shown.layout.move_visual != layout.move_visual) {
        // Larger than the game's letters where the names still find good places; added buttons take that room.
        for (const auto& [names, words] : { std::pair{ 1.3f, 1.1f }, std::pair{ 1.15f, 1.05f }, std::pair{ 1.f, 1.f } }) {
            if (touch_settings.extra != 0 && names > 1.f) continue;
            std::vector<touch::HelpSize> sizes;
            for (const auto& note : notes) {
                const float name = float(font.measure(note.name)) * names, line = float(font.measure(note.line)) * words, high = line_high * names + 9.f;
                if (note.line.empty()) sizes.push_back({ name + 2 * kAside, high });
                else sizes.push_back({ std::max(name, line) + 2 * kAside, high + line_high * words, name + kBetween + line + 2 * kAside, high });
            }
            auto plan = touch::help_plan(layout, notes, sizes);
            shown = { layout, touch_settings.lesson.way, std::move(plan.plates), names, words };
            if (plan.tidy) break;
        }
    }
    const float names = shown.names, words = shown.words;
    const auto& plates = shown.plates;
    // The lines go behind the buttons they pass.
    std::vector<touch::HelpLine> lines;
    for (const auto& plate : plates) lines.insert(lines.end(), plate.lines.begin(), plate.lines.end());
    for (const auto& note : notes) lines.insert(lines.end(), note.links.begin(), note.links.end());
    for (const auto& line : lines) {
        for (const float aside : { -1.f, 1.f }) paint.line(line.from_x + aside, line.from_y + aside, line.to_x + aside, line.to_y + aside, kDark, false, .8f);
        paint.line(line.from_x, line.from_y, line.to_x, line.to_y, kLightGold, false);
    }
    draw_touch_field(framebuffer, paint);
    paint.level = paint.dim = 1.f;
    for (const auto& line : lines) paint.disc(line.to_x, line.to_y, 3.f, kLightGold);
    for (std::size_t at = 0; at < plates.size(); ++at) {
        const auto& [box, row, own_lines, about] = plates[at];
        const auto& note = notes[at];
        if (!box.shown()) continue;
        paint.well(box);
        const float y = std::round(box.y + 6.f);
        if (row) {
            paint.words_larger(font, box.x + kAside + float(font.measure(note.name)) * names * .5f, y, note.name, kLit, names);
            paint.words_larger(font, box.x + box.width - kAside - float(font.measure(note.line)) * words * .5f, std::round(y + line_high * (names - words) * .5f), note.line, kPlain, words);
        } else {
            paint.words_larger(font, box.centre_x(), y, note.name, kLit, names);
            if (!note.line.empty()) paint.words_larger(font, box.centre_x(), std::round(y + line_high * names), note.line, kPlain, words);
        }
    }
    paint.heading(touch::help_title(), "Diablo II Help", kLit, 1.5f, true);
    paint.letters = 1.3f;
    paint.stone_button(touch::help_close(), "Close", TouchPainter::Stone::Lit, touch_help.on({ touch::PagePart::Close }));
}

}  // namespace d2d::client
