// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/layout.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <numbers>
#include <optional>

namespace d2d::client::touch {
namespace {

// The drawings' pixels to a logical unit, on a Galaxy S24 Ultra (3120 x 1440 over 600 rows).
constexpr float kDrawn = 2.4f;

// A round control as the drawings give it: from the safe area's right and bottom edges, in their pixels.
struct Drawn { float right, bottom, radius; };

struct Places {
    Drawn attack;
    std::array<Drawn, kSkillButtons> skills;            // the arc, then the ones the player adds
    Drawn life_full, life_low, mana_full, mana_low, weapon, rejuvenation;
};
constexpr Places kWithSecond{
    { 345, 256, 146 },
    { { { 701.5f, 205.9f, 94 }, { 665.8f, 419.4f, 94 }, { 514, 573.9f, 94 }, { 301.1f, 613.3f, 94 }, { 930, 430, 94 }, { 905, 650, 94 }, { 680, 880, 94 }, { 335, 1045, 94 } } },
    { 160, 790, 100 }, { 160, 840, 150 }, { 450, 804, 92 }, { 455, 815, 130 }, { 130, 1110, 85 }, { 700, 680, 90 } };
constexpr Places kFlickOnly{
    { 246, 256, 146 },
    { { { 628.9f, 215.8f, 110 }, { 576, 454.3f, 110 }, { 390.2f, 613, 110 }, { 146.4f, 627.9f, 110 }, { 850, 440, 110 }, { 940, 690, 110 }, { 805, 905, 110 }, { 455, 1085, 110 } } },
    { 294, 840, 100 }, { 284, 880, 150 }, { 530, 790, 92 }, { 580, 810, 128 }, { 120, 1090, 85 }, { 730, 640, 90 } };
constexpr Drawn kSecondButton{ 104.1f, 523.5f, 94 };
constexpr Drawn kWeaponBeside{ 560, 1030, 85 };       // where a short safe area leaves no room under Map and Menu

Box from_corner(const Drawn& drawn) {
    const float scale = layout_scale() / kDrawn;
    return round_box(viewport_width - safe_inset.right - drawn.right * scale, viewport_height - safe_inset.bottom - drawn.bottom * scale, drawn.radius * scale);
}

bool touching(const Box& one, const Box& other, float gap) {
    return std::hypot(one.centre_x() - other.centre_x(), one.centre_y() - other.centre_y()) < (one.width + other.width) * .5f + gap;
}

void keep_on(Box& box) {
    box.x = std::clamp(box.x, safe_inset.left, std::max(safe_inset.left, viewport_width - safe_inset.right - box.width));
    box.y = std::clamp(box.y, safe_inset.top, std::max(safe_inset.top, viewport_height - safe_inset.bottom - box.height));
}

// Moved by the player or made larger, but never off the safe area. A move counts from where the button shows, so its own place is kept on first.
void move_by(Box& box, const LayoutState::Offset& offset) {
    if (!box.shown()) return;
    keep_on(box);
    box.x += offset.x;
    box.y += offset.y;
    keep_on(box);
}

constexpr std::array kField{ int(kSkillFirst), kSkillFirst + 1, kSkillFirst + 2, kSkillFirst + 3, kSkillFirst + 4, kSkillFirst + 5, kSkillFirst + 6, kSkillFirst + 7, int(kAttackButton), int(kLife), int(kMana),
                             int(kMenu), int(kMap), int(kPage), int(kWeapon), int(kInteract), int(kRejuvenation), int(kNames), int(kChat) };
constexpr std::array kChips{ int(kChipBag), int(kChipSkills), int(kChipStats), int(kChipQuest), int(kChipBind) };

template <std::size_t Count>
int nearest(const Layout& layout, const std::array<int, Count>& among, float x, float y) {
    int best = -1;
    float least = kButtonReach;
    for (const int button : among) {
        if (!layout[button].shown()) continue;
        const float past = past_rim(layout[button], x, y);
        if (past < least) { least = past; best = button; }
    }
    return best;
}

} // namespace

std::array<Box, 4> belt_fan(const Box& globe) {
    const float scale = layout_scale() / kDrawn, radius = 90 * scale, reach = 330 * scale;
    std::array<Box, 4> fan{};
    for (std::size_t column = 0; column < fan.size(); ++column) {
        const float angle = (188.f - 32.f * float(column)) * std::numbers::pi_v<float> / 180.f;   // left to right, as the belt is
        fan[column] = round_box(globe.centre_x() + std::cos(angle) * reach, globe.centre_y() - std::sin(angle) * reach, radius);
        fan[column].x = std::clamp(fan[column].x, safe_inset.left, std::max(safe_inset.left, viewport_width - safe_inset.right - 2 * radius));
        fan[column].y = std::clamp(fan[column].y, safe_inset.top, std::max(safe_inset.top, viewport_height - safe_inset.bottom - 2 * radius));
    }
    return fan;
}

Layout layout_boxes() {
    Layout out;
    const auto& state = layout_state;
    const auto& places = state.second_button ? kWithSecond : kFlickOnly;
    const float scale = layout_scale() / kDrawn;
    const auto size_of = [&](int button) { return 1.f + .1f * float(std::clamp(state.sized[std::size_t(button)], kSmallest, kLargest)); };
    const auto place = [&](int button, const Drawn& drawn) {
        auto& box = out.buttons[std::size_t(button)];
        box = from_corner({ drawn.right, drawn.bottom, drawn.radius * size_of(button) });
        move_by(box, state.moved[std::size_t(button)]);
    };
    const auto top_box = [&](float from_right, float size) { return round_box(viewport_width - safe_inset.right - from_right * scale, safe_inset.top + 104 * scale, 90 * scale * size); };
    const auto at_top = [&](int button, float from_right) {
        auto& box = out.buttons[std::size_t(button)];
        box = top_box(from_right, size_of(button));
        move_by(box, state.moved[std::size_t(button)]);
    };
    constexpr float kMenuRight = 100, kMapRight = 296;
    at_top(kMenu, kMenuRight);
    at_top(kMap, kMapRight);
    at_top(kNames, 492);
    at_top(kChat, 688);
    place(kAttackButton, places.attack);
    for (int slot = 0; slot < kSkillButtons; ++slot) if (slot < kArcSkills || (state.extra >> (slot - kArcSkills) & 1U) != 0) place(kSkillFirst + slot, places.skills[std::size_t(slot)]);
    if (state.second_button) place(kPage, kSecondButton);
    const auto grown = [](const Drawn& full, const Drawn& low, float growth) {
        const float part = std::clamp(growth, 0.f, 1.f);
        return Drawn{ std::lerp(full.right, low.right, part), std::lerp(full.bottom, low.bottom, part), std::lerp(full.radius, low.radius, part) };
    };
    place(kLife, grown(places.life_full, places.life_low, state.hurt));
    place(kMana, grown(places.mana_full, places.mana_low, state.drained));
    if (state.rejuvenation) place(kRejuvenation, places.rejuvenation);
    if (state.weapon) {
        // By the standard places alone: one the player moved or made larger mustn't change where the weapon's move counts from.
        Box usual = from_corner(places.weapon);
        keep_on(usual);
        const bool no_room = std::ranges::any_of(std::array{ kMenuRight, kMapRight }, [&](float from_right) {
            Box top = top_box(from_right, 1.f);
            keep_on(top);
            return touching(usual, top, 4.f);
        });
        place(kWeapon, no_room ? kWeaponBeside : places.weapon);
    }
    if (state.interact) place(kInteract, { places.skills[0].right + 250, places.skills[0].bottom - 30, 96 });

    // The stick comes up wherever the left thumb lands, and rests where it reaches without a stretch.
    out.move_visual = round_box(safe_inset.left + 392 * scale, viewport_height - safe_inset.bottom - 302 * scale, 200 * scale);
    move_by(out.move_visual, state.stick_moved);
    float left_controls = std::min({ out.skill(0).x, out.skill(1).x, from_corner(places.rejuvenation).x, from_corner({ places.skills[0].right + 250, 0, 96 }).x });
    for (int slot = kArcSkills; slot < kSkillButtons; ++slot) if (out.skill(slot).shown()) left_controls = std::min(left_controls, out.skill(slot).x);
    const float move_top = std::min(viewport_height * .38f, out.move_visual.y);
    out.move = { 0.f, move_top, std::clamp(left_controls - 8.f, out.move_visual.x + out.move_visual.width, std::max(out.move_visual.x + out.move_visual.width, viewport_width * .5f)),
                 viewport_height - move_top };

    // The quest line at the top left: read at a glance, out of both thumbs' way.
    out.quest_track = { safe_inset.left + 10.f, safe_inset.top + 10.f, 206.f, 88.f };

    // The panels' chips, where the fight has its quests: they are never up together.
    constexpr float kChip = 62.4f, kChipGap = 3.6f;
    for (std::size_t chip = 0; chip < kChips.size(); ++chip) {
        const std::size_t row = chip / 3, column = chip % 3;
        out.buttons[std::size_t(kChips[chip])] = { safe_inset.left + 6.f + float(column) * (kChip + kChipGap), safe_inset.top + 6.f + float(row) * (kChip + kChipGap), kChip, kChip };
    }
    return out;
}

Box warning_place(const Layout& layout, float width, float height) {
    constexpr float kGap = 11.f;
    const float scale = layout_scale() / kDrawn;
    Box out{ viewport_width - safe_inset.right - (688.f + 90.f) * scale - kGap - width, safe_inset.top + kGap, width, height };
    for (int tries = 0; tries < kButtonCount; ++tries) {
        const auto over = [&](int button) {
            const auto& box = layout[button];
            return box.shown() && box.x < out.x + out.width + 2.f && box.x + box.width > out.x - 2.f && box.y < out.y + out.height && box.y + box.height > out.y;
        };
        const auto found = std::ranges::find_if(kField, over);
        if (found == kField.end()) break;
        out.x = layout[*found].x - kGap - width;
    }
    return out;
}

Box beside_use(const Layout& layout) {
    const float scale = layout_scale() / kDrawn, radius = 105.f * scale;
    const float x = std::min(layout.move_visual.x + layout.move_visual.width + 103.f * scale + radius, viewport_width * .5f - radius);
    return round_box(std::round(x), std::round(viewport_height - safe_inset.bottom - 350.f * scale), radius);
}

int button_at(const Layout& layout, float x, float y) { return nearest(layout, kField, x, y); }

int bind_slot_at(const Layout& layout, float x, float y) {
    constexpr std::array kSlots{ int(kSkillFirst), kSkillFirst + 1, kSkillFirst + 2, kSkillFirst + 3, kSkillFirst + 4, kSkillFirst + 5, kSkillFirst + 6, kSkillFirst + 7, int(kAttackButton) };
    return nearest(layout, kSlots, x, y);
}

int chip_at(const Layout& layout, float x, float y) { return nearest(layout, kChips, x, y); }

bool crowded(const Layout& layout, int button) {
    const Box& box = button == kButtonCount ? layout.move_visual : layout[button];
    if (button != kButtonCount && touching(box, layout.move_visual, 0.f)) return true;
    return std::ranges::any_of(kField, [&](int other) { return other != button && layout[other].shown() && touching(box, layout[other], 0.f); });
}

bool crowded_ever(int button) {
    const float hurt = layout_state.hurt, drained = layout_state.drained;
    const bool either = std::ranges::any_of(std::array{ 0, 1, 2, 3 }, [&](int grown) {
        layout_state.hurt = float(grown & 1);
        layout_state.drained = float(grown >> 1);
        return crowded(layout_boxes(), button);
    });
    layout_state.hurt = hurt;
    layout_state.drained = drained;
    return either || crowded(layout_boxes(), button);        // and as they are now: growing, a globe moves too
}

bool over_hero(const Box& box) {
    constexpr float kHeroUp = 233.f, kHeroRadius = 158.f;    // his middle on 600 rows, and the ground round him that a fight needs
    const float scale = layout_scale();
    return std::hypot(box.centre_x() - viewport_width * .5f, box.centre_y() - viewport_height * kHeroUp / 600.f) < kHeroRadius * scale;
}

Box arrange_place() {
    // On a narrow screen it's to the left, clear of the right thumb's buttons.
    const float left = std::round(std::max(safe_inset.left + 4.f, std::min(viewport_width * .5f - 250.f, viewport_width - safe_inset.right - 880.f)));
    return { left, safe_inset.top + (viewport_height < kLowScreen ? 4.f : 16.7f), 500.f, 266.7f };
}

bool under_arrange(const Box& box) {
    const auto window = arrange_place();
    const float x = std::clamp(box.centre_x(), window.x, window.x + window.width), y = std::clamp(box.centre_y(), window.y, window.y + window.height);
    return past_rim(box, x, y) < 0.f;
}

std::optional<LayoutState::Offset> out_from_under(int button) {
    constexpr float kStep = 12.f;
    const auto box_now = [&] { const auto layout = layout_boxes(); return button == kButtonCount ? layout.move_visual : layout[button]; };
    auto& place = button == kButtonCount ? layout_state.stick_moved : layout_state.moved[std::size_t(button)];
    const auto kept = place;
    if (const Box box = box_now(); (kept.x == 0.f && kept.y == 0.f) || !box.shown() || !arrange_place().contains(box.centre_x(), box.centre_y())) return std::nullopt;
    place = {};
    const Box own = box_now();
    const auto clear = [&] { const Box box = box_now(); return !under_arrange(box) && !over_hero(box) && !crowded_ever(button); };
    std::optional<LayoutState::Offset> found;
    if (clear()) found = place;
    float least = found ? 0.f : 1e9f;
    for (float y = safe_inset.top; y + own.height <= viewport_height - safe_inset.bottom; y += kStep)
        for (float x = safe_inset.left; x + own.width <= viewport_width - safe_inset.right; x += kStep) {
            const float away = std::hypot(x - own.x, y - own.y);
            if (away >= least) continue;
            place = { x - own.x, y - own.y };
            if (!clear()) continue;
            least = away;
            found = place;
        }
    place = kept;
    return found;
}

FreePlaces free_places() {
    constexpr float kStep = 12.f;
    const auto kept = layout_state;
    FreePlaces out;
    for (int extra = 0; extra < kExtraSkills; ++extra) {
        if ((kept.extra >> extra & 1U) != 0) continue;
        const auto button = std::size_t(kSkillFirst + kArcSkills + extra);
        const unsigned others = layout_state.extra;
        layout_state.extra |= 1U << extra;
        layout_state.moved[button] = {};
        layout_state.sized[button] = 0;
        const auto clear = [&] { return !crowded_ever(int(button)) && !over_hero(layout_boxes()[int(button)]) && !under_arrange(layout_boxes()[int(button)]); };
        const Box own = layout_boxes()[int(button)];
        auto& best = out[std::size_t(extra)];
        if (clear()) { best = own; continue; }
        float least = 1e9f;
        LayoutState::Offset found;
        for (float y = safe_inset.top; y + own.height <= viewport_height - safe_inset.bottom; y += kStep)
            for (float x = viewport_width * .52f; x + own.width <= viewport_width - safe_inset.right; x += kStep) {
                const float away = std::hypot(x - own.x, y - own.y);
                if (away >= least) continue;
                layout_state.moved[button] = { x - own.x, y - own.y };
                if (!clear()) continue;
                least = away;
                found = layout_state.moved[button];
                best = Box{ x, y, own.width, own.height };
            }
        layout_state.moved[button] = found;
        if (!best) layout_state.extra = others;              // no room: the next may have some
    }
    layout_state = kept;
    return out;
}

bool chrome_hit(float x, float y) {
    const auto layout = layout_boxes();
    return button_at(layout, x, y) >= 0 || layout.move.contains(x, y);
}

} // namespace d2d::client::touch
