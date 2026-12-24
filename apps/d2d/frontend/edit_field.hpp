// SPDX-License-Identifier: GPL-3.0-or-later
// A menu's edit box (rules::EditBox) on the screen: its keys, letters, mouse and clipboard, and its drawing (FUN_004ffe50).
#pragma once

#include "frontend/edit_input.hpp"
#include "ui.hpp"

#include <font.hpp>
#include <palette.hpp>

#include <cstdint>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::client {

struct Scene;

struct EditOutcome { bool entered = false, changed = false; };
EditOutcome drive_edit_field(EditField& field, std::span<const EditInput> inputs, const Mouse& mouse, bool shift, std::uint32_t now_ms, const d2d::font::Font& font);
void set_edit_text(EditField& field, std::string_view text, const d2d::font::Font& font);
[[nodiscard]] std::string edit_text(const EditField& field);
void draw_edit_field(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const d2d::palette::Palette& pal, const EditField& field, std::uint32_t now_ms);

}  // namespace d2d::client
