// SPDX-License-Identifier: GPL-3.0-or-later
#include "frontend/finger_menus.hpp"

#include "common.hpp"
#include "frontend/connecting_rules.hpp"
#include "frontend/create_rules.hpp"
#include "frontend/edit_field.hpp"
#include "frontend/edit_input.hpp"
#include "frontend/frontend.hpp"
#include "frontend/wide_select.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/menus.hpp"
#include "render/canvas.hpp"
#include "scene.hpp"
#include "session/touch_paint.hpp"
#include "session/touch_pixels.hpp"
#include "ui.hpp"

#include <d2s.hpp>
#include <dc6.hpp>
#include <edit_box.hpp>
#include <font.hpp>
#include <palette.hpp>
#include <text_box.hpp>
#include <text_units.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {
namespace {

using Stone = TouchPainter::Stone;

std::string string_of(const Scene& scene, std::uint16_t id, const char* fallback) {
    const auto found = lookup_string(scene, id);
    return found ? u16_to_utf8(*found) : std::string(fallback);
}

float middle_of(const touch::Box& box, const d2d::font::Font& font, float share = .5f) { return std::round(box.y + box.height * share - float(font.line_height()) * .5f); }

/** Lines wrapped and centred in `box`, in the large letters if they fit. */
void draw_lines(const TouchPainter& paint, const Scene& scene, const touch::Box& box, const std::vector<std::string_view>& lines, const TouchColour& colour) {
    constexpr int kSpace = 4, kAll = 4000;
    for (const auto* font : { &scene.font24, &scene.font }) {
        if (font->line_height() <= 0) continue;
        const auto rows = d2d::font::text_box_rows(lines, 0, kAll, int(box.width) - 24, kAll, font->line_height(), [&](std::string_view text) { return font->measure(text); }, 0, 0, kSpace);
        const float high = float(int(rows.size()) * (font->line_height() + kSpace) - kSpace);
        if (high > box.height - 8.f && font != &scene.font) continue;
        float y = std::round(box.centre_y() - high * .5f);
        for (const auto& row : rows) {
            paint.words_centred(*font, box.centre_x(), y, row.text, colour);
            y += float(font->line_height() + kSpace);
        }
        return;
    }
}

std::vector<std::string_view> split_lines(std::string_view text) {
    std::vector<std::string_view> lines;
    while (!text.empty()) {
        const auto end = text.find('\n');
        lines.push_back(text.substr(0, end));
        text = end == std::string_view::npos ? std::string_view{} : text.substr(end + 1);
    }
    return lines;
}

/** The screen behind a question, as dark as the board's. */
void darken_all(const Canvas& canvas) { canvas.darken(0, 0, canvas.width(), int(touch::kMenuHigh), 3, 10); }

void draw_question(const TouchPainter& paint, const Scene& scene, const touch::AskPlaces& places, const std::vector<std::string_view>& lines) {
    paint.window(places.window);
    paint.well(places.words);
    draw_lines(paint, scene, places.words, lines, touch_colours::kPlain);
}

bool asked(const CharSelectUI& select_ui) { return select_ui.confirm_delete || select_ui.confirm_convert || select_ui.pick_difficulty || !select_ui.popup.empty(); }

void lay_frame(Picture& onto, const d2d::dc6::Frame& frame, const d2d::palette::Palette& palette, int left) {
    for (int y = 0; y < std::min(int(frame.height), onto.height); ++y)
        for (int x = 0; x < std::min(int(frame.width), onto.width - left); ++x)
            if (const auto index = frame.pixels[std::size_t(y) * frame.width + std::size_t(x)]; index != 0) {
                const auto colour = palette[index];
                std::ranges::copy(std::array<std::uint8_t, 4>{ colour.r, colour.g, colour.b, 0xFF }, onto.at(left + x, y).begin());
            }
}

/** `picture` at (left, top), `light` of it; what's see-through in it isn't drawn. */
void lay(std::vector<std::uint8_t>& framebuffer, const Picture& picture, int left, int top, float light = 1.f) {
    const int wide = fb_width(framebuffer);
    for (int y = std::max(0, -top); y < std::min(picture.height, int(kScreenHeight) - top); ++y)
        for (int x = std::max(0, -left); x < std::min(picture.width, wide - left); ++x) {
            const auto colour = picture.at(x, y);
            if (colour[3] == 0) continue;
            auto* pixel = &framebuffer[(std::size_t(top + y) * std::size_t(wide) + std::size_t(left + x)) * 4];
            for (std::size_t channel = 0; channel < 3; ++channel) pixel[channel] = std::uint8_t(float(colour[channel]) * light);
        }
}

/** Dark letters cut into `button`'s stone, with the light on their lower edge. Their own dark outline is left out: it runs them together. */
void cut_letters(Picture& button, const Scene& scene, const d2d::font::Font& font, const std::vector<std::string_view>& lines, int down) {
    constexpr int kTop = 100, kRows = 200;                   // where a line is drawn to be read back
    constexpr float kFaint = .2f, kWhole = .42f, kApart = 1.5f;   // what of a letter's light counts, and from one line to the next
    const auto cut = unramped({ 18, 14, 10, 0xFF }), caught = unramped({ 150, 148, 144, 0xFF });
    struct Ink { int left = kScreenWidth, top = kRows, right = 0, foot = 0; std::vector<std::uint8_t> seen; };
    std::vector<Ink> inks;
    int high = 0;
    for (const auto line : lines) {
        auto& ink = inks.emplace_back();
        ink.seen.resize(std::size_t(kScreenWidth) * kScreenHeight * 4);
        const Canvas canvas(ink.seen);
        TouchPainter(canvas, scene, &scene.pal).words_centred(font, float(kScreenWidth) * .5f, float(kTop), line, { 255, 255, 255 });
        for (int y = 0; y < kRows; ++y)
            for (int x = 0; x < int(kScreenWidth); ++x)
                if (ink.seen[(std::size_t(y) * kScreenWidth + std::size_t(x)) * 4] > 50) {
                    ink.left = std::min(ink.left, x); ink.right = std::max(ink.right, x + 1);
                    ink.top = std::min(ink.top, y); ink.foot = std::max(ink.foot, y + 1);
                }
        high = std::max(high, ink.foot - ink.top);
    }
    const float white = float(unramped({ 255, 255, 255, 0xFF }).r);
    const int apart = int(std::lround(float(high) * kApart)), whole = high + apart * (int(lines.size()) - 1);
    for (std::size_t row = 0; row < inks.size(); ++row) {
        const auto& ink = inks[row];
        const int left = (button.width - (ink.right - ink.left)) / 2 + down, top = (button.height - whole) / 2 + apart * int(row) + down;
        for (const auto& [colour, off] : { std::pair{ caught, 1 }, std::pair{ cut, 0 } })
            for (int y = ink.top; y < ink.foot; ++y)
                for (int x = ink.left; x < ink.right; ++x) {
                    const float light = float(ink.seen[(std::size_t(y) * kScreenWidth + std::size_t(x)) * 4]) / white;
                    const float part = std::clamp((light - kFaint) / (kWhole - kFaint), 0.f, 1.f);
                    const int onto_x = left + x - ink.left + off, onto_y = top + y - ink.top + off;
                    if (part <= 0.f || onto_x < 0 || onto_y < 0 || onto_x >= button.width || onto_y >= button.height) continue;
                    const auto pixel = button.at(onto_x, onto_y);
                    const std::array channels{ colour.r, colour.g, colour.b };
                    for (std::size_t channel = 0; channel < channels.size(); ++channel) pixel[channel] = std::uint8_t(std::lround(float(pixel[channel]) * (1.f - part) + float(channels[channel]) * part));
                }
    }
}

}  // namespace

bool FingerMenus::has(Screen screen) {
    return screen == Screen::CharSelect || screen == Screen::CharCreate || screen == Screen::TcpIp || screen == Screen::Cinematics || screen == Screen::Credits || screen == Screen::Endgame;
}

void FingerMenus::begin(bool shown, int view_width, float keyboard) {
    on_ = shown;
    view_ = { float(view_width), touch::safe_inset.left, touch::safe_inset.right };
    keyboard_ = keyboard;
    if (on_) return;
    for (const auto& [button, place] : old_places_) {
        button->x = place[0];
        button->y = place[1];
        button->width = place[2];
        button->height = place[3];
    }
    old_places_.clear();
    slide_.clear();
    typing = false;
}

void FingerMenus::put(Button& button, const touch::Box& box) {
    old_places_.try_emplace(&button, std::array{ button.x, button.y, button.width, button.height });
    button.x = int(box.x - view_.side());
    button.y = int(box.y);
    button.width = int(box.width);
    button.height = int(box.height);
}

void FingerMenus::place(CharSelectUI& select_ui) {
    const auto places = touch::roster_places(view_);
    const auto ask = touch::ask_places(view_);
    const auto difficulties = touch::difficulty_places(view_);
    put(select_ui.create_btn, places.create);
    put(select_ui.convert_btn, places.convert);
    put(select_ui.delete_btn, places.remove);
    put(select_ui.cancel_btn, places.exit);
    put(select_ui.ok_btn, places.ok);
    put(select_ui.popup_no, ask.no);
    put(select_ui.popup_yes, ask.yes);
    put(select_ui.popup_ok, ask.alone);
    for (std::size_t at = 0; at < select_ui.difficulty_btn.size(); ++at) put(select_ui.difficulty_btn[at], difficulties.entry[at]);
}

void FingerMenus::place(CharCreateUI& create_ui) {
    const auto places = touch::typing_places(view_, keyboard_);
    const auto ask = touch::ask_places(view_);
    put(create_ui.cancel_btn, places.exit);
    put(create_ui.ok_btn, places.ok);
    put(create_ui.ask_cancel, ask.no);
    put(create_ui.ask_yes, ask.yes);
    put(create_ui.ask_close, ask.alone);
}

void FingerMenus::place(TcpIpUI& tcpip) {
    const auto places = touch::typing_places(view_, keyboard_);
    const auto choices = touch::tcpip_places(view_);
    put(tcpip.host, choices.host);
    put(tcpip.join, choices.join);
    put(tcpip.cancel, touch::exit_place(view_));
    put(tcpip.box_cancel, places.exit);
    put(tcpip.box_ok, places.ok);
    put(tcpip.popup_ok, touch::ask_places(view_).alone);
}

void FingerMenus::place(CinematicsUI& cinematics) {
    const auto places = touch::cinematics_places(view_);
    for (std::size_t at = 0; at < cinematics.entry.size(); ++at) put(cinematics.entry[at], places.entry[at]);
    put(cinematics.cancel, touch::exit_place(view_));
}

void FingerMenus::place(CreditsUI& credits) { put(credits.exit, touch::exit_place(view_)); }

bool FingerMenus::drive_roster(CharSelectUI& select_ui, int count, const Mouse& mouse, std::uint32_t now_ms) {
    constexpr std::uint32_t kTwiceMs = 500;                  // FUN_0043a9d0
    const auto places = touch::roster_places(view_);
    const auto slot = [&] { return places.slot_at(float(mouse.x) + view_.side(), float(mouse.y)); };
    if (mouse.press_this_frame && under(places.list(), mouse)) slide_.press(float(mouse.y), select_ui.scroll / touch::RosterPlaces::kColumns);
    if (!slide_.held()) return false;
    const int last = charselect_max_scroll(count) / touch::RosterPlaces::kColumns;
    select_ui.scroll = touch::RosterPlaces::kColumns * slide_.slide(float(mouse.y), touch::RosterPlaces::kPitch, last);
    if (mouse.down) return false;
    const int chosen = slide_.release() && mouse.release_this_frame ? slot() : -1;
    if (chosen < 0 || select_ui.scroll + chosen >= count) return false;
    const bool twice = select_ui.selected == select_ui.scroll + chosen && now_ms - select_ui.last_click_ms < kTwiceMs;
    select_ui.selected = select_ui.scroll + chosen;
    select_ui.last_click_ms = now_ms;
    return twice;
}

bool FingerMenus::drive_creation(CharCreateUI& create_ui, const Mouse& mouse) {
    if (!mouse.release_this_frame || create_ui.selected < 0) return false;
    const auto places = touch::typing_places(view_, keyboard_);
    if (under(places.field, mouse)) { typing = true; return true; }
    if (under(places.first, mouse)) {
        constexpr int kClassicClasses = 5;                   // the Druid and the Assassin are the expansion's
        if (kUiToSaveClass[std::size_t(create_ui.selected)] < kClassicClasses) create_ui.expansion = !create_ui.expansion;
        return true;
    }
    if (under(places.second, mouse)) { create_ui.hardcore = !create_ui.hardcore; return true; }
    return mouse.y >= kNameTop;                              // the old ticks' places are only words now
}

void FingerMenus::drive_address(const Mouse& mouse) {
    if (mouse.release_this_frame && under(field(), mouse)) typing = true;
}

bool FingerMenus::on_ending(const Mouse& mouse) const { return under(touch::ending_place(view_), mouse); }

void FingerMenus::lay_picture(std::vector<std::uint8_t>& framebuffer) const {
    const Canvas canvas(framebuffer);
    canvas.clear();
    const std::size_t across = std::size_t(kScreenWidth) * 4, wide = std::size_t(fb_width(framebuffer)) * 4, left = std::size_t(view_.side()) * 4;
    for (std::size_t row = 0; row < kScreenHeight; ++row) std::memcpy(&framebuffer[row * wide + left], &picture_[row * across], across);
}

void FingerMenus::draw_button(const TouchPainter& paint, const Button& button, const std::string& words, bool lit, bool dead) const {
    const touch::Box box{ float(button.x) + view_.side(), float(button.y), float(button.width), float(button.height) };
    auto larger = paint;
    larger.letters = words.find('\n') != std::string::npos || box.height > 120.f ? 1.5f : 1.2f;   // two lines are in the small letters, and OK has the room
    larger.stone_button(box, words, dead ? Stone::Dead : lit ? Stone::Lit : Stone::Plain, !dead && button.hovered && button.pressed);
}

void FingerMenus::draw_field(const TouchPainter& paint, const Scene& scene, const std::string& label, const EditField& edit, std::uint32_t elapsed_ms) const {
    using namespace touch_colours;
    constexpr float kIn = 10.f;
    constexpr std::uint32_t kBlinkMs = 250;
    const auto box = field();
    paint.well(box);
    const float labelled = std::min(float(scene.font.measure(label)), box.width * .4f);
    draw_lines(paint, scene, { box.x + kIn, box.y, labelled + 26.f, box.height }, { label }, kWords);
    const float left = std::round(box.x + labelled + 26.f + 2.f * kIn);
    const touch::Box well{ left, box.y + kIn, box.x + box.width - kIn - left, box.height - 2.f * kIn };
    paint.well(well);
    paint.outline(well, typing ? kGlow : kEdgeGold, 2);
    const auto view = edit.box.view();
    const auto part = [&](int from, int end) { return d2d::tbl::units_text(std::u16string_view(view.text).substr(std::size_t(from), std::size_t(end - from))); };
    const std::string whole = part(0, int(view.text.size()));
    const auto& font = paint.largest(whole + "_", well.width - 2.f * kIn, std::min(well.height, float(scene.font24.line_height())));
    const float x = well.x + kIn, y = middle_of(well, font);
    if (view.selected_from != view.selected_to) {
        const float from = float(font.measure(part(0, view.selected_from)));
        paint.fill({ x + from, y - 2.f, float(font.measure(part(view.selected_from, view.selected_to))), float(font.line_height()) + 4.f }, { 64, 64, 64 });
    }
    static_cast<void>(paint.words(font, x, y, whole, kLit));  // their ends aren't needed
    if (typing && elapsed_ms / kBlinkMs % 2 != 0) static_cast<void>(paint.words(font, x + float(font.measure(part(0, view.caret))), y, "_", kLit));
}

void FingerMenus::make_select(const Scene& scene, const touch::RosterPlaces& places) {
    const std::array<std::uint64_t, 4> wanted{ std::uint64_t(view_.width), std::uint64_t(places.left) << 32 | std::uint64_t(places.right), fingerprint(scene.pal), ramp_number() };
    if (std::exchange(select_art_.made_for, wanted) == wanted) return;
    Picture old(kScreenWidth, kScreenHeight);
    blit_dc6_grid(old.pixels, scene.charselect_bg, scene.pal, 0, 0, scene.bg_tiles_across);
    select_art_.screen = wide_select(old, int(view_.width), int(places.left), int(places.right));
    for (std::size_t at = 3; at < select_art_.screen.pixels.size(); at += 4) select_art_.screen.pixels[at] = 0xFF;
    select_art_.buttons.clear();
    Picture box(kSlotW, kSlotH);
    for (std::uint32_t half = 0; half < scene.charselect_box.frames_per_direction() && half < 2; ++half) lay_frame(box, scene.charselect_box.frame(0, half), scene.pal, half == 0 ? 0 : 256);
    select_art_.chosen = resized(box, int(places.slot[0].width), kSlotH, 20, false);
}

void FingerMenus::draw_old_button(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const d2d::font::Font& font, const Button& button, const std::string& words, bool dead) {
    const auto& sprite = scene.tall_button;
    const touch::Box box{ float(button.x) + view_.side(), float(button.y), float(button.width), float(button.height) };
    const bool pressed = !dead && button.hovered && button.pressed;
    const auto key = std::pair{ words, pressed };
    auto found = select_art_.buttons.find(key);
    if (found == select_art_.buttons.end()) {
        Picture art(168, 60);                                // as large as the game's own, whatever's there
        for (int y = 0; y < art.height; ++y) for (int x = 0; x < art.width; ++x) art.at(x, y)[3] = 0xFF;
        if (sprite.frames_per_direction() > 0) lay_frame(art, sprite.frame(0, pressed && sprite.frames_per_direction() > 1 ? 1 : 0), scene.pal, 0);
        found = select_art_.buttons.emplace(key, wide_button(art, button.width, button.height)).first;
        cut_letters(found->second, scene, font, split_lines(words), pressed ? 1 : 0);
    }
    lay(framebuffer, found->second, int(box.x), int(box.y), dead ? .52f : pressed ? .85f : 1.f);
}

void FingerMenus::draw(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const CharSelectUI& select_ui, std::uint32_t elapsed_ms) {
    using namespace touch_colours;
    const auto places = touch::roster_places(view_);
    const Canvas canvas(framebuffer);
    TouchPainter paint(canvas, scene, &scene.pal);           // first: it reads the display's ramp
    paint.lifted = true;
    make_select(scene, places);
    std::ranges::copy_n(select_art_.screen.pixels.begin(), std::ptrdiff_t(std::min(framebuffer.size(), select_art_.screen.pixels.size())), framebuffer.begin());
    const auto& small = scene.font;
    const int count = int(scene.saves.size());
    const bool picked = select_ui.selected >= 0 && select_ui.selected < count;

    if (picked) {
        const auto& words = scene.saves[std::size_t(select_ui.selected)].name;
        const auto& font = scene.font42.line_height() > 0 && float(scene.font42.measure(words)) <= places.name.width - 20.f ? scene.font42 : paint.largest(words, places.name.width - 20.f, places.name.height);
        paint.words_centred(font, places.name.centre_x(), middle_of(places.name, font), words, &font == &scene.font42 ? kPlain : kWords);
    }
    for (int at = 0; at < touch::RosterPlaces::kSlots && select_ui.scroll + at < count; ++at) {
        const auto& box = places.slot[std::size_t(at)];
        const int index = select_ui.scroll + at;
        const auto& header = scene.saves[std::size_t(index)];
        if (index == select_ui.selected) lay(framebuffer, select_art_.chosen, int(box.x), int(box.y));
        const float beside = std::min(104.f, box.width * .28f), left = box.x + beside, room = box.width - beside - 8.f;
        const auto line = [&](const std::string& words, float middle, const TouchColour& colour, const d2d::font::Font& wanted) {
            const auto& font = wanted.line_height() > 0 && float(wanted.measure(words)) <= room ? wanted : small;
            static_cast<void>(paint.words(font, left, std::round(box.y + middle - float(font.line_height()) * .5f), words, colour));   // its end isn't needed
        };
        line(char_title(header) + header.name, 24.f, header.hardcore() ? kLess : kWords, scene.font24);
        line(level_class_line(scene, header), 47.f, kPlain, small);
        if (header.refused) line(header.version < d2d::d2s::kMinVersion ? "BEFORE PATCH 1.10" : "DAMAGED SAVE", 66.f, kLess, small);
        else if (header.expansion()) line(string_of(scene, 0x58cb, "EXPANSION CHARACTER"), 66.f, { kTextGreen[0], kTextGreen[1], kTextGreen[2] }, small);
    }
    if (const int most = charselect_max_scroll(count); most > 0) {   // the old bar in its groove, without its arrows: the list slides
        constexpr std::uint32_t kThumb = 4;
        const float x = places.right + float(kScrollX - 601), top = float(kScrollUpTop);
        const float high = float(kScrollH - kScrollArrow) * float(select_ui.scroll) / float(most);
        const auto& sprite = scene.charselect_scroll;
        if (sprite.frames_per_direction() > kThumb) canvas.picture(sprite.frame(0, kThumb), scene.pal, int(x), int(std::round(top + high)));
        else paint.fill({ x, std::round(top + high), float(kScrollWidth), float(kScrollArrow) }, kEdgeGold);
    }
    const bool classic = picked && !scene.saves[std::size_t(select_ui.selected)].expansion();
    const std::array under{ select_ui.cancel_label, select_ui.delete_label + "\n" + select_ui.delete_label2, select_ui.convert_label + "\n" + select_ui.convert_label2, select_ui.create_label + "\n" + select_ui.create_label2 };
    const auto fits = [&](const d2d::font::Font& font) {     // the four alike
        return font.line_height() > 0 && std::ranges::all_of(under, [&](std::string_view words) { return std::ranges::all_of(split_lines(words), [&](std::string_view line) { return float(font.measure(line)) <= places.exit.width - 32.f; }); });
    };
    const auto& letters = fits(scene.font30) ? scene.font30 : fits(scene.font24) ? scene.font24 : fits(small) || scene.font_exocet10.line_height() <= 0 ? small : scene.font_exocet10;
    draw_old_button(framebuffer, scene, letters, select_ui.cancel_btn, under[0]);
    draw_old_button(framebuffer, scene, letters, select_ui.delete_btn, under[1], !picked);
    draw_old_button(framebuffer, scene, letters, select_ui.convert_btn, under[2], !classic);
    draw_old_button(framebuffer, scene, letters, select_ui.create_btn, under[3]);
    draw_old_button(framebuffer, scene, scene.font42.line_height() > 0 ? scene.font42 : letters, select_ui.ok_btn, select_ui.ok_label, !select_ui.ok_btn.do_switch);
    // The figures over the words, as they are on the old one: a wide weapon covers the text beside it.
    for (int at = 0; at < touch::RosterPlaces::kSlots && select_ui.scroll + at < count; ++at) {
        const auto& box = places.slot[std::size_t(at)];
        draw_save_figure(canvas, scene, scene.saves[std::size_t(select_ui.scroll + at)], int(box.x + std::min(44.f, box.width * .12f)), int(box.y) + kSlotH - 1 - 13, elapsed_ms);
    }
    if (!asked(select_ui)) return;
    darken_all(canvas);
    if (select_ui.pick_difficulty) {
        const auto window = touch::difficulty_places(view_);
        paint.window(window.window);
        paint.well(window.heading);
        draw_lines(paint, scene, window.heading, { select_ui.difficulty_heading }, kWords);
        for (std::size_t at = 0; at < select_ui.difficulty_btn.size(); ++at) draw_button(paint, select_ui.difficulty_btn[at], select_ui.difficulty_label[at], false, at == 2 && !select_ui.hell_open);
        return;
    }
    const auto ask = touch::ask_places(view_);
    if (select_ui.confirm_delete || select_ui.confirm_convert) {
        draw_question(paint, scene, ask, select_ui.confirm_delete ? std::vector<std::string_view>{ select_ui.delete_text }
                                                                 : std::vector<std::string_view>(select_ui.convert_text.begin(), select_ui.convert_text.end()));
        draw_button(paint, select_ui.popup_no, select_ui.no_label);
        draw_button(paint, select_ui.popup_yes, select_ui.yes_label);
        return;
    }
    draw_question(paint, scene, ask, { select_ui.popup });
    draw_button(paint, select_ui.popup_ok, select_ui.ok_label);
}

void FingerMenus::draw(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const CharCreateUI& create_ui, std::uint32_t elapsed_ms) {
    using namespace touch_colours;
    picture_.resize(std::size_t(kScreenWidth) * kScreenHeight * 4);
    draw_heroes(picture_, scene, create_ui, elapsed_ms);
    lay_picture(framebuffer);
    const Canvas canvas(framebuffer);
    const TouchPainter paint(canvas, scene, &scene.pal);
    const auto places = touch::typing_places(view_, keyboard_);
    const float middle = view_.width * .5f;
    draw_button(paint, create_ui.cancel_btn, create_ui.cancel_label);
    if (create_ui.selected < 0) {
        const auto words = string_of(scene, 0x1407, "Select Hero Class");
        paint.heading({ middle - touch::kMenuWide * .5f, 20.f, touch::kMenuWide, 60.f }, words, kWords, 1.3f);
    } else {
        draw_field(paint, scene, string_of(scene, 0x1405, "CHARACTER NAME"), create_ui.edit, elapsed_ms);
        const auto tick = [&](const touch::Box& box, const std::string& words, const d2d::dc6::Sprite& sprite, std::uint32_t frame, bool ticked) {
            constexpr float kTick = 34.f;
            paint.well(box);
            paint.outline(box, kEdgeGold, 1);
            paint.art({ box.x + 20.f, std::round(box.centre_y() - kTick * .5f), kTick, kTick }, sprite, frame, { .pal = &scene.charselect_pal });
            const float left = box.x + 20.f + kTick + 14.f;
            const auto& font = paint.largest(words, box.x + box.width - left - 8.f, std::min(box.height, float(scene.font24.line_height())));
            static_cast<void>(paint.words(font, left, middle_of(box, font), words, ticked ? kLit : kOld));   // its end isn't needed
        };
        const bool locked = kUiToSaveClass[std::size_t(create_ui.selected)] >= 5 && scene.clickbox_grey.frames_per_direction() > 0;
        tick(places.first, create_ui.expansion_label, locked ? scene.clickbox_grey : scene.clickbox, !locked && create_ui.expansion ? 1 : 0, create_ui.expansion);
        tick(places.second, create_ui.hardcore_label, scene.clickbox, create_ui.hardcore ? 1 : 0, create_ui.hardcore);
        draw_button(paint, create_ui.ok_btn, create_ui.ok_label, true, !create_ui.ok_live);
        const auto words = class_words(scene, create_ui.selected);
        const auto& font = paint.largest(words.name, touch::kMenuWide, 60.f);
        const touch::Box under_name{ std::round(middle - 230.f), 532.f, 460.f, 60.f };
        paint.words_centred(font, middle, 528.f - float(font.line_height()), words.name, kWords);
        const auto rows = d2d::font::text_box_rows(std::string_view(words.about), 0, 600, int(under_name.width), 600, scene.font.line_height(), [&](std::string_view text) { return scene.font.measure(text); });
        float y = under_name.y;
        for (const auto& row : rows) {
            paint.words_centred(scene.font, middle, y, row.text, kPlain);
            y += float(scene.font.line_height()) + 4.f;
        }
    }
    if (create_ui.ask == CreateAnswer::made) return;
    darken_all(canvas);
    draw_question(paint, scene, touch::ask_places(view_), split_lines(create_ui.ask_text));
    if (create_ui.ask == CreateAnswer::warn_hardcore) {
        draw_button(paint, create_ui.ask_cancel, create_ui.close_label);
        draw_button(paint, create_ui.ask_yes, create_ui.ok_label);
    } else draw_button(paint, create_ui.ask_close, create_ui.close_label);
}

void FingerMenus::draw(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const TcpIpUI& tcpip, std::uint32_t elapsed_ms, bool connecting) {
    using namespace touch_colours;
    picture_.resize(std::size_t(kScreenWidth) * kScreenHeight * 4);
    constexpr int kTilesAcross = 4;
    blit_dc6_grid(picture_, scene.tcpip_bg, scene.pal, 0, 0, kTilesAcross);
    lay_picture(framebuffer);
    const Canvas canvas(framebuffer);
    const TouchPainter paint(canvas, scene, &scene.pal);
    const float middle = view_.width * .5f;
    const auto ask = touch::ask_places(view_);
    if (tcpip.box_open && !connecting) {
        const auto places = touch::typing_places(view_, keyboard_);
        draw_button(paint, tcpip.box_cancel, tcpip.cancel_label);
        draw_field(paint, scene, "HOST IP ADDRESS", tcpip.edit, elapsed_ms);
        draw_button(paint, tcpip.box_ok, tcpip.ok_label, true, tcpip.edit.box.text().empty());
        paint.words_centred(scene.font, middle, places.first.y + 24.f, tcpip.prompt, kPlain);
        return;
    }
    paint.heading({ middle - touch::kMenuWide * .5f, 20.f, touch::kMenuWide, 60.f }, tcpip.heading, kWords, 1.4f);
    if (tcpip.has_ip) paint.words_centred(scene.font, middle, 100.f, tcpip.ip_label, kPlain);
    paint.words_centred(scene.font, middle, 124.f, tcpip.ip, kPlain);
    draw_button(paint, tcpip.cancel, tcpip.cancel_label);
    draw_button(paint, tcpip.host, tcpip.host_label, false, !tcpip.has_ip);
    draw_button(paint, tcpip.join, tcpip.join_label, false, !tcpip.has_ip);
    if (!connecting && tcpip.popup.empty()) return;
    darken_all(canvas);
    const std::string wait = string_of(scene, connecting_screen(false).string_id, "PLEASE WAIT");
    draw_question(paint, scene, ask, { connecting ? std::string_view(wait) : std::string_view(tcpip.popup) });
    if (!connecting) draw_button(paint, tcpip.popup_ok, tcpip.ok_label);
}

void FingerMenus::draw(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const CinematicsUI& cinematics) {
    picture_.resize(std::size_t(kScreenWidth) * kScreenHeight * 4);
    blit_dc6_grid(picture_, scene.background, scene.pal, 0, 0, scene.bg_tiles_across);
    lay_picture(framebuffer);
    const Canvas canvas(framebuffer);
    const TouchPainter paint(canvas, scene, &scene.pal);
    const auto window = touch::cinematics_places(view_);
    paint.window(window.window);
    paint.well(window.heading);
    draw_lines(paint, scene, window.heading, { cinematics.heading }, touch_colours::kWords);
    for (std::size_t at = 0; at < cinematics.entry.size(); ++at) draw_button(paint, cinematics.entry[at], cinematics.labels[at], false, int(at) >= cinematics.unlocked);
    draw_button(paint, cinematics.cancel, cinematics.cancel_label);
}

void FingerMenus::draw(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const CreditsUI& credits, std::uint32_t elapsed_ms) {
    picture_.resize(std::size_t(kScreenWidth) * kScreenHeight * 4);
    render_credits(picture_, scene, credits, elapsed_ms, false);
    lay_picture(framebuffer);
    const Canvas canvas(framebuffer);
    draw_button(TouchPainter(canvas, scene, &scene.pal), credits.exit, credits.exit_label);
}

void FingerMenus::draw(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const EndgameUI& endgame) {
    picture_.resize(std::size_t(kScreenWidth) * kScreenHeight * 4);
    render_endgame(picture_, scene, endgame, false);
    lay_picture(framebuffer);
    const Canvas canvas(framebuffer);
    TouchPainter(canvas, scene, &scene.pal).stone_button(touch::ending_place(view_), endgame.ok_label, Stone::Lit, endgame.pressed);
}

}  // namespace d2d::client
