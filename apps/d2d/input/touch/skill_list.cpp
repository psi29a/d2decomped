// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/skill_list.hpp"

#include "input/touch/layout.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <numbers>
#include <vector>

namespace d2d::client::touch {
namespace {

// The drawing's pixels, 2.4 to a logical unit.
constexpr float kFarOut = 405.f, kPairApart = 165.f, kFirstRadius = 88.f, kSecondRadius = 70.f;   // from the attack button's middle; between a pair's
constexpr float kLandsWithin = 1.25f;                        // of a place's radius
constexpr float kCardWide = 600.f, kCardHigh = 430.f, kHand = 300.f;   // a hand hides this much each side of its fingertip

float drawn() { return layout_scale() / 2.4f; }

}  // namespace

Box SkillList::square(int index, float scroll) const { return { std::round(row.x + lead + float(index) * step - scroll), std::round(row.y + (row.height - side) * .5f), std::round(side), std::round(side) }; }

float SkillList::end(int count) const { return std::max(0.f, 2 * lead + float(count) * step - (step - side) - row.width); }

SkillList skill_list(ListPlace place) {
    const float unit = drawn();
    SkillList out;
    out.side = 266 * unit;
    out.step = 274 * unit;
    out.lead = 9 * unit;
    const float right = viewport_width - safe_inset.right, foot = viewport_height - safe_inset.bottom, left = safe_inset.left + 60 * unit;
    out.done = { right - 330 * unit, safe_inset.top + 24 * unit, 306 * unit, 180 * unit };
    const float room = (place == ListPlace::Top ? out.done.x : right - 860 * unit) - 24 * unit - left;   // at the bottom it ends before the buttons
    out.row = { left, place == ListPlace::Top ? out.done.y : foot - 350 * unit, std::min(2080 * unit, room), 284 * unit };
    out.reach = out.row;
    out.walk = layout_boxes().move;
    float words = std::max(safe_inset.left + 8.f, right - 2123 * unit);
    if (place == ListPlace::Bottom) {
        constexpr float kOver = 6.f, kClear = 12.f, kWalkFrom = 10.f, kWalkTop = 104.f, kWalkTo = 589.f;   // above the row it's still the row's
        out.reach = { 0.f, out.row.y - kOver, out.row.x + out.row.width + kClear, viewport_height - out.row.y + kOver };
        out.walk = { kWalkFrom, kWalkTop, std::min(kWalkTo, viewport_width * .454f) - kWalkFrom, out.reach.y - kWalkTop };
        words = std::max(words, std::min(out.walk.x + out.walk.width - 568 * unit, right - 1700 * unit));   // Undo beside it, not in it
    }
    out.words = { words, foot - 606 * unit, 560 * unit, 142 * unit };
    out.undo = { words + 568 * unit, out.words.y, 230 * unit, out.words.height };
    return out;
}

SkillPlaces skill_places(const Layout& fight) {
    const float unit = drawn();
    SkillPlaces out;
    out.attack = fight[kAttackButton];
    for (int slot = 0; slot < kSkillButtons; ++slot) {
        const Box& box = fight.skill(slot);
        if (!box.shown()) continue;
        const auto& moved = layout_state.moved[std::size_t(kSkillFirst + slot)];
        if (slot >= kArcSkills && moved.x == 0.f && moved.y == 0.f) {   // the added ones further out than the first four, in an arc of their own
            constexpr std::array kAngles{ 161.f, 144.9f, 118.f, 95.7f };
            constexpr float kFirstOut = 745.f, kSecondOut = 580.f;
            const float angle = kAngles[std::size_t(slot - kArcSkills)] * std::numbers::pi_v<float> / 180.f;
            const auto box_at = [&](float from_attack, float radius) {
                return round_box(viewport_width - safe_inset.right + (std::cos(angle) * from_attack - 345.f) * unit, viewport_height - safe_inset.bottom - (std::sin(angle) * from_attack + 256.f) * unit, radius * unit);
            };
            out.first[std::size_t(slot)] = box_at(kFirstOut, kFirstRadius);
            out.second[std::size_t(slot)] = box_at(kSecondOut, kSecondRadius);
            continue;
        }
        const float across = box.centre_x() - out.attack.centre_x(), down = box.centre_y() - out.attack.centre_y(), away = std::max(1.f, std::hypot(across, down));
        const float far_out = std::max(away, kFarOut * unit);   // one the player has moved further stays there
        const auto box_at = [&](float from_attack, float radius) {
            return round_box(std::clamp(out.attack.centre_x() + across / away * from_attack, safe_inset.left + radius, viewport_width - safe_inset.right - radius),
                             std::clamp(out.attack.centre_y() + down / away * from_attack, safe_inset.top + radius, viewport_height - safe_inset.bottom - radius), radius);
        };
        out.first[std::size_t(slot)] = box_at(far_out, kFirstRadius * unit);
        out.second[std::size_t(slot)] = box_at(far_out - kPairApart * unit, kSecondRadius * unit);
    }
    return out;
}

SkillPlaces skill_places() {
    auto out = skill_places(layout_boxes());
    const auto own = [](int button) { const auto& moved = layout_state.moved[std::size_t(button)]; return moved.x != 0.f || moved.y != 0.f || layout_state.sized[std::size_t(button)] != 0; };
    bool any = own(kAttackButton);
    for (int slot = 0; slot < kSkillButtons; ++slot) any = any || own(kSkillFirst + slot);
    if (!any) return out;

    // What the list has on the screen: the row, the words over it, Done, a change's words and its Undo, and the card.
    const auto list = skill_list();
    const Box hint{ list.row.centre_x() - 150.f, list.row.y - 40.f, 300.f, 40.f };
    const std::array taken{ list.reach, hint, list.done, list.words, list.undo, skill_card(viewport_width, 0.f) };
    std::vector<Box> put;
    const auto meets = [](const Box& one, const Box& other) { return std::hypot(one.centre_x() - other.centre_x(), one.centre_y() - other.centre_y()) < (one.width + other.width) * .5f - .5f; };
    const auto clear = [&](const Box& box) {
        constexpr float kGap = 2.f;
        const auto covers = [&](const Box& other) {
            const float across = box.centre_x() - std::clamp(box.centre_x(), other.x, other.x + other.width), down = box.centre_y() - std::clamp(box.centre_y(), other.y, other.y + other.height);
            return std::hypot(across, down) < box.width * .5f + kGap;
        };
        return box.x >= safe_inset.left && box.y >= safe_inset.top && box.x + box.width <= viewport_width - safe_inset.right && box.y + box.height <= viewport_height - safe_inset.bottom
            && std::ranges::none_of(taken, covers) && std::ranges::none_of(put, [&](const Box& other) { return meets(box, other); });
    };
    // The nearest place that is free, from where it is; the pair together, so that they stay a pair.
    const auto settle = [&](Box& first, Box* second) {
        if (second && meets(first, *second)) {               // pushed together at the screen's edge: the second one goes inward
            const float across = viewport_width * .5f - first.centre_x(), down = viewport_height * .5f - first.centre_y(), away = std::max(1.f, std::hypot(across, down)), apart = (first.width + second->width) * .5f + 1.f;
            second->x = first.centre_x() + across / away * apart - second->width * .5f;
            second->y = first.centre_y() + down / away * apart - second->height * .5f;
        }
        constexpr float kStep = 6.f;
        constexpr int kWays = 32;
        for (float away = 0.f; away < viewport_width; away += kStep)
            for (int way = 0; way < (away > 0.f ? kWays : 1); ++way) {
                const float turn = (float(way) / float(kWays) - .25f) * 2.f * std::numbers::pi_v<float>;   // up first
                const auto shifted = [&](Box box) { box.x += std::cos(turn) * away; box.y += std::sin(turn) * away; return box; };
                if (!clear(shifted(first)) || (second && !clear(shifted(*second)))) continue;
                put.push_back(first = shifted(first));
                if (second) put.push_back(*second = shifted(*second));
                return true;
            }
        return false;
    };
    bool whole = settle(out.attack, nullptr);
    for (const bool moved : { false, true })                 // those where they always were stay there, if they can
        for (int slot = 0; slot < kSkillButtons; ++slot)
            if (const auto place = std::size_t(slot); out.first[place].shown() && own(kSkillFirst + slot) == moved) whole = whole && settle(out.first[place], &out.second[place]);
    if (whole) return out;
    const auto kept = layout_state;                          // no room for them all: the standard places have it
    layout_state.moved = {};
    layout_state.sized = {};
    const auto standard = skill_places(layout_boxes());
    layout_state = kept;
    return standard;
}

SkillPlace landing(const SkillPlaces& places, float x, float y) {
    SkillPlace best;
    float least = kLandsWithin;
    const auto look = [&](SkillPlace place) {
        const Box& box = places.box(place);
        if (!box.shown()) return;
        const float away = std::hypot(x - box.centre_x(), y - box.centre_y()) / std::max(1.f, box.width * .5f);
        if (away < least) { least = away; best = place; }
    };
    look({ kAttackBind, false });
    for (int slot = 0; slot < kSkillButtons; ++slot) { look({ slot, false }); look({ slot, true }); }
    return best;
}

Box skill_card(float x, float y) {
    const float unit = drawn(), wide = kCardWide * unit, high = kCardHigh * unit, hand = kHand * unit;
    const float left = safe_inset.left + 4.f, right = viewport_width - safe_inset.right - 4.f;
    Box card{ std::max(left, viewport_width - safe_inset.right - (layout_state.extra != 0 ? 1820 : 1640) * unit), viewport_height - safe_inset.bottom - 792 * unit, wide, high };
    const bool covered = x > card.x - hand && x < card.x + wide + hand && y < card.y + high && y > card.y - hand;   // the arm comes from below
    if (!covered) return card;
    card.x = x - hand - wide >= left ? x - hand - wide : std::min(x + hand, right - wide);
    return card;
}

} // namespace d2d::client::touch
