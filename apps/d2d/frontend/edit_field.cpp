// SPDX-License-Identifier: GPL-3.0-or-later
#include "frontend/edit_field.hpp"

#include "frontend/edit_input.hpp"
#include "scene.hpp"
#include "ui.hpp"

#include <edit_box.hpp>
#include <font.hpp>
#include <palette.hpp>
#include <text_units.hpp>

#include <SDL3/SDL_clipboard.h>
#include <SDL3/SDL_stdinc.h>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::client {

static d2d::rules::EditBox::Width width_in(const d2d::font::Font& font) {
    return [&font](std::u16string_view text) { return font.measure(d2d::tbl::units_text(text)); };
}

void set_edit_text(EditField& field, std::string_view text, const d2d::font::Font& font) { field.box.set_text(d2d::tbl::text_units(text), width_in(font)); }
std::string edit_text(const EditField& field) { return d2d::tbl::units_text(field.box.text()); }

EditOutcome drive_edit_field(EditField& field, std::span<const EditInput> inputs, const Mouse& mouse, bool shift, std::uint32_t now_ms, const d2d::font::Font& font) {
    constexpr std::uint32_t kFrameMs = 40;
    constexpr std::size_t kMostPasted = 0x200;           // game.exe reads no more
    const auto width = width_in(font);
    const std::u16string before = field.box.text();
    EditOutcome outcome;
    for (const auto& input : inputs) switch (input.kind) {
        case EditInput::Kind::letter: static_cast<void>(field.box.character(input.unit, width)); break;    // one the box won't take isn't an error
        case EditInput::Kind::key: field.box.key(input.key, input.shift, width); break;
        case EditInput::Kind::enter: outcome.entered = true; break;
        case EditInput::Kind::command: {
            std::u16string clipboard;
            const bool pastes = input.command == d2d::rules::EditCommand::paste;
            if (pastes)
                if (const std::unique_ptr<char, decltype(&SDL_free)> held{ SDL_GetClipboardText(), SDL_free }; held) clipboard = d2d::tbl::text_units(std::string_view(held.get()).substr(0, kMostPasted));
            static_cast<void>(field.box.command(input.command, clipboard, width));
            if (!pastes && !clipboard.empty()) SDL_SetClipboardText(d2d::tbl::units_text(clipboard).c_str());
            break;
        }
    }
    const auto& place = field.box.place();
    const bool on_it = mouse.x >= place.left && mouse.x < place.left + place.width && mouse.y > place.bottom - place.height && mouse.y < place.bottom;
    if ((mouse.press_this_frame && on_it) || (field.box.held() && mouse.down && now_ms - field.stepped_ms >= kFrameMs)) {
        field.box.mouse(mouse.x, mouse.y, now_ms, shift, width);
        field.stepped_ms = now_ms;
    }
    if (!mouse.down) field.box.release();
    outcome.changed = field.box.text() != before;
    return outcome;
}

// FUN_004ffe50: the text in FontFormal12, the selected part of it over a box of the colour nearest (64, 64, 64) (FUN_004fb180),
// and "_" at the caret, 250 ms on and 250 off.
void draw_edit_field(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const d2d::palette::Palette& pal, const EditField& field, std::uint32_t now_ms) {
    const auto& font = scene.font_formal12;
    const auto& place = field.box.place();
    const auto view = field.box.view();
    const auto text = [&](int first, int last) { return d2d::tbl::units_text(std::u16string_view(view.text).substr(std::size_t(first), std::size_t(last - first))); };
    const int x = place.left + place.pad_x, baseline = place.bottom - place.height + place.pad_y + 16;
    if (view.selected_from != view.selected_to) {
        const int left = x + font.measure(text(0, view.selected_from)), right = left + font.measure(text(view.selected_from, view.selected_to));
        const auto shade = pal[pal.nearest(64, 64, 64)];
        for (int row = std::max(baseline + 2 - font.tbl_height(), 0); row < std::min(baseline + 2, int(kScreenHeight)); ++row)
            for (int column = std::max(left, 0); column < std::min(right, int(kScreenWidth)); ++column) {
                auto* pixel = &framebuffer[(std::size_t(row) * kScreenWidth + std::size_t(column)) * 4];
                pixel[0] = shade.r; pixel[1] = shade.g; pixel[2] = shade.b;
            }
    }
    font.draw_tinted_baseline(framebuffer, kScreenWidth, kScreenHeight, pal, x, baseline, text(0, int(view.text.size())), 255, 255, 255);
    if (((now_ms / 250) & 1) != 0) font.draw_tinted_baseline(framebuffer, kScreenWidth, kScreenHeight, pal, x + font.measure(text(0, view.caret)), baseline, "_", 255, 255, 255);
}

}  // namespace d2d::client
