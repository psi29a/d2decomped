// SPDX-License-Identifier: GPL-3.0-or-later
// The touch layer drawn: over the panels here, over the fight in touch_fight_draw.cpp.
#include "panels/panels.hpp"
#include "render/canvas.hpp"
#include "screen.hpp"
#include "session.hpp"
#include "session/touch_paint.hpp"

#include "common.hpp"
#include "input/touch/binding.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"
#include "input/touch/sign.hpp"
#include "input/touch/theme.hpp"
#include "scene.hpp"
#include "skills/pad.hpp"

#include <d2s_items.hpp>
#include <durability_alert.hpp>
#include <palette.hpp>
#include <skills.hpp>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <utility>

namespace d2d::client {

std::pair<int, int> ClientSession::touch_warning_spot() const {
    constexpr std::uint32_t kParts = 11;                     // the whole figure, no part worn out
    int left = 1000, right = 0, top = 1000, foot = -1000;
    for (std::uint32_t part = 0; part < std::min(kParts, scene->duro_icon.frames_per_direction()); ++part) {
        const auto& frame = scene->duro_icon.frame(0, part);
        for (int y = 0; y < int(frame.height); ++y)
            for (int x = 0; x < int(frame.width); ++x) {
                if (frame.pixels[std::size_t(y) * frame.width + std::size_t(x)] == 0) continue;
                left = std::min(left, x + frame.offset_x); right = std::max(right, x + frame.offset_x + 1);
                top = std::min(top, y + frame.offset_y - int(frame.height) + 1); foot = std::max(foot, y + frame.offset_y - int(frame.height) + 2);
            }
    }
    if (right <= left) { left = 0; right = 33; top = -58; foot = 1; }
    const auto place = touch::warning_place(touch::layout_boxes(), float(right - left), float(foot - top));
    return { int(std::lround(place.x)) - left, int(std::lround(place.y)) - top };
}

/** In the original's own place they'd be behind the corner's buttons: beside those, solid, and to be looked at only. */
void ClientSession::draw_touch_warnings(const Canvas& framebuffer) const {
    if (touch_worn_out.empty() && touch_low_ammo.empty()) return;
    const auto& pal = scene->act_pal.entries().empty() ? scene->pal : scene->act_pal;
    const auto [left, bottom] = touch_warning_spot();
    for (const auto& icon : touch_worn_out)
        if (icon.frame >= 0 && icon.frame < int(scene->duro_icon.frames_per_direction())) blit_at_anchor(framebuffer, scene->duro_icon.frame(0, std::uint32_t(icon.frame)), pal, left, bottom);
    auto ammo = touch_low_ammo;
    for (std::size_t at = 0; at < ammo.size(); ++at) { ammo[at].x = left + 5 - 40 * int(at); ammo[at].bottom = bottom + 45; }   // as far from the figure as the original's
    draw_ammo_icons(framebuffer, *scene, ammo);
}

void ClientSession::draw_touch(const Canvas& framebuffer) {
    if (controls.open && controls.by_touch && scene && have_world) { draw_touch_controls(framebuffer); return; }   // a key it asks for comes from another device
    if (!touch::touch_interface_visible(touch_enabled, last_device) || !scene || !have_world) return;
    using namespace touch_colours;
    touch_update_layout();
    const auto chrome = touch::layout_boxes();
    TouchPainter paint(framebuffer, *scene);
    const auto& small = scene->font_small;
    const auto& font = scene->font;
    if (touch_death_shown()) {                               // nothing of the fight's to press by mistake
        paint.letters = 1.2f;
        if (touch_death.ready(wall_ms)) paint.stone_button(touch::death_button(), "Continue", TouchPainter::Stone::Lit, touch_death.held && touch_death.inside);
        return;
    }
    draw_touch_warnings(framebuffer);
    const bool binding = touch_bind != TouchBindPhase::Off, assigning = touch_assign != skillpad::kUnset;
    if (touch_helping()) { draw_touch_help(framebuffer, paint); return; }
    if (touch_arranging) { draw_touch_arrange(framebuffer, paint); return; }
    if (touch_quick_chat()) {                                // over the phone's own keyboard, which is over the Party page's line
        if (touch_page() != touch::Page::None) draw_touch_page(framebuffer, paint);
        draw_touch_quick_chat(paint);
        return;
    }
    if (touch_speaks()) { draw_touch_speech(paint); return; }
    if (touch_list.open && pad_field()) { draw_touch_list(paint); return; }
    if (pad_field()) {
        draw_touch_field(framebuffer, paint);
        if (loot_chooser.open && loot_chooser.touch && !view.dead) draw_touch_loot(paint);
        return;
    }
    if (touch_bag_up()) {
        draw_touch_bag(paint);
        draw_touch_use(paint, touch_beside_box());
        if (touch_talks()) draw_touch_talk(paint);
        return;
    }
    if (touch_talks()) { draw_touch_talk(paint); return; }
    if (touch_page() != touch::Page::None) {
        draw_touch_page(framebuffer, paint);
        draw_touch_use(paint, touch_beside_box());
        return;
    }

    const auto button = [&](const touch::Box& box, std::string_view words, bool active = false) {
        paint.stone_button(box, words, active ? TouchPainter::Stone::Lit : TouchPainter::Stone::Plain, false);
    };
    // The fight's own round stones, with the same signs.
    const auto chip = [&](int id, touch::Sign sign, std::string_view caption, bool active = false, bool notice = false, bool plus = true) {
        const auto& box = chrome[id];
        paint.round_button(box, active ? kSecond : kEdgeGold, [&](const touch::Box& inside) { paint.action(inside, sign); });
        if (!caption.empty()) {                              // the letters have a dark edge of their own: gold on a dark band
            const touch::Box band{ std::round(box.x + 4.f), std::round(box.y + box.height * .52f), std::round(box.width - 8.f), 18.f };
            paint.plate(band, kDimGold, 1.f);
            paint.words_centred(small, band.centre_x(), std::round(band.centre_y() - float(small.line_height()) * .5f), caption, active ? kSecond : kLightGold);
        }
        if (notice) {
            const float x = std::round(box.x + box.width * .82f), y = std::round(box.y + box.height * .16f);
            paint.disc(x, y, 9.f, { 160, 24, 18 });
            paint.words_centred(small, x + 1.f, y - float(small.line_height()) * .5f, plus ? "+" : "!", { 255, 240, 220 });
        }
    };
    const auto chips = [&] {
        chip(touch::kChipBag, touch::Sign::Sword, "Bag", inv_open);
        chip(touch::kChipSkills, touch::Sign::Skills, "Skl", tree_open, touch::points_available(character.stats.get(d2d::d2s::kSkillPts)));
        chip(touch::kChipStats, touch::Sign::Person, "Stats", char_open, touch::points_available(character.stats.get(d2d::d2s::kStatPts)));
        chip(touch::kChipQuest, touch::Sign::Quest, "Quest", quest_log.open, quest_log.touch_notice.active(), false);
        chip(touch::kChipBind, touch::Sign::Skills, binding ? "Done" : "Bind", binding);
    };
    chip(touch::kMenu, touch::Sign::Back, "", binding || assigning);
    if (touch_hides_classic_hud() || binding) chip(touch::kMap, touch::Sign::Map, "", automap.open);

    if (binding || assigning) {
        if (binding) chips();
        else chip(touch::kChipBag, touch::Sign::Sword, "Assign");
        for (int slot = 0; slot <= touch::kAttackBind; ++slot) {
            const auto& box = chrome[slot];
            if (!box.shown()) continue;
            const int id = touch_bound_skill(slot);
            paint.round_button(box, binding && slot == touch_bind_slot ? kSecond : kEdgeGold, [&](const touch::Box& inside) {
                if (paint.has_skill_icon(id)) paint.skill(inside, id);
                else if (skillpad::binds_action(id)) paint.action(inside, id);
            });
            if (!paint.has_skill_icon(id) && !skillpad::binds_action(id)) paint.words_centred(small, box.centre_x(), box.centre_y() - 6.f, slot == touch::kAttackBind ? "-" : std::string_view("12345678").substr(std::size_t(slot), 1), kLightGold);
        }
        const auto& page = chrome[touch::kPage];
        paint.round_button(page, kSecond, [](const touch::Box&) {});
        paint.numeral(page, touch_input.alternate, kSecond);
        if (assigning) {
            const auto* info = scene->skills.get(touch_assign);
            static_cast<void>(paint.words(font, touch::to_viewport_x(280.f), 170, "Assign: " + (info ? info->name : std::string(skillpad::action_label(touch_assign, true)))));   // its end isn't needed
            static_cast<void>(paint.words(font, touch::to_viewport_x(280.f), 195, touch_feedback));
        } else static_cast<void>(paint.words(font, touch::to_viewport_x(280.f), 90, touch_feedback));
    }
    if (binding && touch_bind == TouchBindPhase::PickSkill && !touch_bind_ids.empty()) {
        const float middle_x = touch::to_viewport_x(380.f), middle_y = 270.f;
        const touch::BindingPicker picker{ touch_bind_wheel_page, touch_bind_wheel_at };
        const auto page = picker.visible(int(touch_bind_ids.size()));
        for (int slot = 0; slot < page.shown; ++slot) {
            const int index = std::clamp(page.start + slot, 0, int(touch_bind_ids.size()) - 1);
            const float angle = skillpad::wedge_center(slot, page.shown);
            const float x = std::round(middle_x + std::cos(angle) * skillpad::kBindWheelRx), y = std::round(middle_y + std::sin(angle) * skillpad::kBindWheelRy);
            const int id = touch_bind_ids[std::size_t(index)];
            if (index == picker.selected) paint.ring(x, y, 22.f, kGold);
            if (id < 0) paint.words_centred(small, x, y - 6, skillpad::action_label(id, true));
            else paint.skill_at(id, int(x) - 12, int(y) - 12);
        }
        paint.ring(middle_x, middle_y, 18.f, kDimGold);
        const int pages = touch::BindingPicker::pages(int(touch_bind_ids.size()));
        if (pages > 1) {
            button(touch::translate_legacy_box(touch::kBindingPrevious), "Prev");
            button(touch::translate_legacy_box(touch::kBindingNext), "Next");
        }
        // Under the two buttons, or over them where the screen ends there.
        const float under = touch::kBindingPrevious.y + touch::kBindingPrevious.height + 14;
        paint.words_centred(scene->font, touch::to_viewport_x(322.f), under + 20 <= float(ui_height()) ? under : touch::kBindingPrevious.y - 18,
                            std::to_string(picker.page + 1) + "/" + std::to_string(pages));
    }
    if (binding || assigning) { draw_touch_feedback(paint); return; }

    draw_touch_trade_hint(framebuffer);
    const auto drop = touch_trade_drop();
    std::string_view hint = touch_item_hint;
    if (identify_with >= 0) hint = "Tap an unidentified item . Back cancels";
    if (drop.width > 0.f) {
        const bool inside = drop.contains(touch_pointer.x, touch_pointer.y), buy = touch_stock.tab >= 0;
        hint = inside ? (buy ? "Release to buy" : "Release to sell") : (buy ? "Drag to the inventory grid" : "Drag to the vendor grid");
        const auto shown = touch::translate_legacy_box(drop);
        framebuffer.outline(int(shown.x), int(shown.y), int(shown.x) + int(shown.width), int(shown.y) + int(shown.height),
                            inside ? d2d::palette::Rgba{ 110, 242, 151, 0xFF } : d2d::palette::Rgba{ 145, 137, 116, 0xFF }, inside ? 4 : 2);
    }
    paint.words_centred(small, float(fb_width(framebuffer)) * .5f, float(panel_at_y(440)), hint);
    if (touch_chips_up()) chips();
    if (touch_sheet.open) {
        const auto choice = [&](bool shown, const touch::Box& box, std::string_view words, bool active) { if (shown) button(touch::translate_legacy_box(box), words, active); };
        choice(touch_sheet.show_use, touch_sheet.use, "Use", touch_sheet.chosen == touch::ItemAction::Use);
        choice(touch_sheet.show_sell, touch_sheet.sell, "Sell", touch_sheet.trade_action == touch::ItemAction::Sell);
        choice(touch_sheet.show_buy, touch_sheet.buy, "Buy", touch_sheet.trade_action == touch::ItemAction::Buy);
        choice(touch_sheet.show_confirm(), touch_sheet.confirm, touch_sheet.identifying_target ? "Identify" : "Confirm", touch_sheet.confirming);
        button(touch::translate_legacy_box(touch_sheet.cancel), "Cancel");
    }
    if (touch_hold_fraction > 0.f && touch_item_finger != -1)
        paint.ring(touch::to_viewport_x(touch_item_x), touch_item_y, std::round(22.f + 18.f * touch_hold_fraction), kGold);
    draw_touch_feedback(paint);
}

} // namespace d2d::client
