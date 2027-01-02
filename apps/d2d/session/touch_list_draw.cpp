// SPDX-License-Identifier: GPL-3.0-or-later
// The skills to put on buttons, drawn over the game: the row, the buttons spread apart, and what letting go would do.
#include "input/touch/layout.hpp"
#include "input/touch/skill_list.hpp"
#include "session.hpp"
#include "session/touch_paint.hpp"

#include "common.hpp"
#include "scene.hpp"
#include "skills/pad.hpp"

#include <font.hpp>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <string>
#include <string_view>

namespace d2d::client {
namespace {

using namespace touch_colours;

const d2d::font::Font& large_of(const Scene& scene) { return scene.font24.line_height() > 0 ? scene.font24 : scene.font; }

/** The large letters where they fit. */
void centred(const TouchPainter& paint, const Scene& scene, const touch::Box& box, float middle, std::string_view text, const TouchColour& colour) {
    paint.words_within(large_of(scene), box.width - 24.f, box.centre_x(), middle, text, colour);
}

void dashed_ring(const TouchPainter& paint, const touch::Box& box, const TouchColour& colour) {
    constexpr int kDashes = 14;
    const float x = box.centre_x(), y = box.centre_y(), radius = box.width * .5f - 2.f, turn = 6.2831853f / float(kDashes);
    for (int dash = 0; dash < kDashes; ++dash) {
        const float from = float(dash) * turn, until = from + turn * .55f;
        paint.line(x + std::cos(from) * radius, y + std::sin(from) * radius, x + std::cos(until) * radius, y + std::sin(until) * radius, colour, false);
    }
}

}  // namespace

/** A button with nothing on it: a tap leads to the row of skills. */
void TouchPainter::empty_place(const touch::Box& box, const TouchColour& colour) const {
    disc(std::round(box.centre_x()), std::round(box.centre_y()), std::floor(box.width * .5f), kDark, .55f);
    dashed_ring(*this, box, colour);
}

/** A skill's picture or an action's, as a button. */
void TouchPainter::placed_skill(const touch::Box& box, int id) const {
    round_button(box, touch_colours::kEdgeGold, [&](const touch::Box& inside) {
        if (has_skill_icon(id)) skill(inside, id);
        else if (skillpad::binds_action(id)) action(inside, id);
    });
}

void ClientSession::draw_touch_list(TouchPainter& paint) const {
    using Stone = TouchPainter::Stone;
    const auto& list = touch_list;
    const auto places = touch::skill_list();
    const auto buttons = touch::skill_places();
    const auto ids = touch_pick_ids();
    paint.fill({ 0.f, 0.f, touch::viewport_width, touch::viewport_height }, {}, .3f);
    draw_touch_hurt(paint);
    if (touch_input.move_held() || touch::kListPlace == touch::ListPlace::Top) draw_touch_stick(paint);   // over the row only while a thumb has it
    paint.level = 1.f;

    // The row, its edges cutting those part out of it: there's more that way.
    paint.well(places.row);
    const float left = places.row.x + 2.f, right = places.row.x + places.row.width - 2.f, end = places.end(int(ids.size()));
    const bool from_row = list.carries && list.on == TouchSkillList::On::Row;
    const auto on_button = [&](int id, bool second) {
        for (int slot = 0; slot < touch::kSkillButtons; ++slot) if (buttons.first[std::size_t(slot)].shown() && touch_skill_in({ slot, second }) == id) return true;
        return !second && touch_skill_in({ touch::kAttackBind, false }) == id;
    };
    for (int at = 0; at < int(ids.size()); ++at) {
        const auto box = places.square(at, list.scroll);
        if (box.x + box.width <= left || box.x >= right) continue;
        const int id = ids[std::size_t(at)];
        paint.square_part(box, id, left, right);
        if (box.x < left || box.x + box.width > right) continue;
        float dot = box.x + box.width - 12.f;
        for (const bool second : { true, false }) {
            if (!on_button(id, second)) continue;
            paint.disc(dot, box.y + 12.f, 7.f, kDark);
            paint.disc(dot, box.y + 12.f, 5.f, second ? kSecond : kFirstRest);
            dot -= 16.f;
        }
        if (from_row && id == list.skill) paint.fill(box, kDark, .65f);
        else if (id == list.picked) paint.outline(box, kGlow, 4);
    }
    constexpr int kFades = 8;
    constexpr float kFade = 6.f;
    for (int step = 0; step < kFades; ++step) {
        const float seen = .8f * float(kFades - step) / float(kFades), inset = float(step) * kFade;
        if (list.scroll > 1.f) paint.fill({ left + inset, places.row.y + 2.f, kFade, places.row.height - 4.f }, kDark, seen);
        if (list.scroll < end - 1.f) paint.fill({ right - inset - kFade, places.row.y + 2.f, kFade, places.row.height - 4.f }, kDark, seen);
    }
    paint.stone_button(places.done, "Done", Stone::Lit, list.on == TouchSkillList::On::Done && list.inside);

    // The buttons, the one it would land on with the skill in it already.
    const bool undoes = touch_list_undoes();
    const auto place = [&](touch::SkillPlace spot) {
        const auto& box = buttons.box(spot);
        if (!box.shown()) return;
        const auto& colour = spot.slot == touch::kAttackBind ? kGold : spot.second ? kSecond : kFirstRest;
        const bool lands = list.carries && list.over == spot, left_empty = list.carries && list.on == TouchSkillList::On::Place && list.from == spot && !lands;
        const int id = lands ? list.skill : left_empty ? (list.over.shown() ? touch_skill_in(list.over) : int(skillpad::kEmpty)) : touch_skill_in(spot);
        if (id == skillpad::kEmpty) paint.empty_place(box, colour);
        else paint.placed_skill(box, id);
        const bool changed = undoes && std::ranges::any_of(list.before, [&](const auto& one) { return one.first == spot; });
        if (lands || (changed && !list.carries)) paint.button_glow(box, colour, 1.f);
    };
    place({ touch::kAttackBind, false });
    for (int slot = 0; slot < touch::kSkillButtons; ++slot) { place({ slot, false }); place({ slot, true }); }

    // What to do, or what was done and its Undo.
    if (undoes && !list.carries) {
        paint.well(places.words);
        centred(paint, *scene, places.words, places.words.centre_y(), list.told, kLit);
        paint.stone_button(places.undo, "Undo", Stone::Plain, list.on == TouchSkillList::On::Undo && list.inside);
    } else if (!list.carries) {
        const std::string words = list.picked != skillpad::kUnset ? "Tap a button for " + touch_skill_name(list.picked) : "Drag a skill to a button";
        const auto& font = scene->font;
        const float wide = float(font.measure(words)) + 28.f, y = places.row.y > touch::viewport_height * .5f ? places.row.y - 38.f : places.row.y + places.row.height + 8.f;
        const touch::Box bar{ std::round(places.row.centre_x() - wide * .5f), std::round(y), wide, 30.f };
        paint.well(bar);
        paint.words_centred(font, bar.centre_x(), std::round(bar.centre_y() - float(font.line_height()) * .5f), words, kTitle);
    }
    if (list.carries) draw_touch_list_card(paint);
    draw_touch_told(paint, touch::viewport_width * .5f, touch::viewport_height * .62f);
}

/** The skill in the hand, and what letting go would do. */
void ClientSession::draw_touch_list_card(TouchPainter& paint) const {
    const auto& list = touch_list;
    const auto card = touch::skill_card(list.x, list.y);
    const float unit = card.width / 600.f, middle = card.centre_x();
    const bool from_button = list.on == TouchSkillList::On::Place, lands = list.over.shown();
    const bool attack = lands && list.over.slot == touch::kAttackBind;
    const int plain = from_button && list.from.slot == touch::kAttackBind ? 0 : int(skillpad::kEmpty);
    const bool removes = from_button && !lands && list.skill != plain;
    const auto& colour = removes ? kFoe : lands && !attack && !list.over.second ? kFirstRest : lands ? kSecond : kEdge;
    paint.fill(card, kDark, .93f);
    paint.outline(card, colour, 3);
    const auto bar = [&](const touch::Box& box) {
        paint.button_glow(box, kFoe, 1.f);
        paint.fill({ std::round(box.x + box.width * .12f), std::round(box.centre_y() - 4.f), std::round(box.width * .76f), 8.f }, kFoe);
    };
    const float top = card.y + 135 * unit;
    if (lands && !attack) {                                  // its button's pair, the one it lands on lit
        const touch::SkillPlace one{ list.over.slot, false }, two{ list.over.slot, true };
        const auto first = touch::round_box(middle - 70 * unit, top, 100 * unit), second = touch::round_box(middle + 125 * unit, top + 25 * unit, 78 * unit);
        const auto show = [&](touch::SkillPlace spot, const touch::Box& box, const TouchColour& line) {
            const bool lit = list.over == spot;
            const int id = lit ? list.skill : from_button && list.from == spot ? touch_skill_in(list.over) : touch_skill_in(spot);
            paint.level = lit ? 1.f : .45f;
            if (id == skillpad::kEmpty) paint.empty_place(box, line);
            else paint.placed_skill(box, id);
            paint.level = 1.f;
            if (lit) paint.button_glow(box, line, 1.f);
        };
        show(one, first, kFirstRest);
        show(two, second, kSecond);
    } else {
        const auto box = touch::round_box(middle, top, 100 * unit);
        paint.placed_skill(box, list.skill);
        if (removes) bar(box);
    }
    const std::string name = touch_skill_name(list.skill);
    const int was = lands ? touch_skill_in(list.over) : int(skillpad::kEmpty);
    const std::string words = removes ? (plain == 0 ? "Let go for Attack" : "Let go to remove") : lands ? touch_place_word(list.over) + ": " + name : name;
    const std::string more = removes ? name : !lands ? "Drag it to a button" : list.over == list.from ? "Stays here" : was == skillpad::kEmpty ? "Was empty" : from_button ? "Swaps with " + touch_skill_name(was) : "Was " + touch_skill_name(was);
    centred(paint, *scene, card, card.y + 305 * unit, words, removes ? kFoe : kLit);
    paint.words_within(scene->font, card.width - 16.f, middle, card.y + 372 * unit, more, kPlain);
    if (lands) return;                                       // it's in the button
    const auto hand = touch::round_box(list.x, list.y - 14.f, 88 * unit);
    paint.placed_skill(hand, list.skill);
    if (removes) bar(hand);
}

}  // namespace d2d::client
