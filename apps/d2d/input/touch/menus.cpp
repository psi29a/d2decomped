// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/menus.hpp"

#include "input/touch/layout.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>

namespace d2d::client::touch {
namespace {

constexpr float kMargin = 10.f, kGap = 3.4f, kNarrowSide = 160.f, kLeastSide = 100.f, kButtonHigh = 83.f, kTopHigh = 79.f;

/** Beside a button: less where the side is narrow, so its words fit. */
float margin(const MenuView& view) { return view.side() < kNarrowSide ? 4.f : kMargin; }

/** The buttons' room in the left and the right side. */
Box left_side(const MenuView& view, float y, float high) {
    const float left = std::max(margin(view), view.inset_left);
    return { std::round(left), y, std::round(view.side() - margin(view) - left), high };
}
Box right_side(const MenuView& view, float y, float high) {
    const float left = view.width - view.side() + margin(view);
    return { std::round(left), y, std::round(view.width - std::max(margin(view), view.inset_right) - left), high };
}
Box in_middle(const MenuView& view, float y, float wide, float high) { return { std::round((view.width - wide) * .5f), y, wide, high }; }

ColumnPlaces column(const MenuView& view, const Box& window, float heading, float first, float wide, float high, int count) {
    ColumnPlaces places;
    places.window = window;
    places.heading = in_middle(view, window.y + 12.f, wide, heading);
    for (int at = 0; at < count; ++at) places.entry[std::size_t(at)] = in_middle(view, std::round(first + float(at) * (high + kGap)), wide, high);
    return places;
}

}  // namespace

bool MenuView::has_sides() const { return side() - 2.f * kMargin >= kLeastSide && side() - kMargin - std::max(inset_left, inset_right) >= kLeastSide; }

int RosterPlaces::slot_at(float x, float y) const {
    const auto found = std::ranges::find_if(slot, [&](const Box& box) { return box.contains(x, y); });
    return found == slot.end() ? -1 : int(found - slot.begin());
}

Box RosterPlaces::list() const {
    const auto& first = slot[0];
    const auto& last = slot.back();
    return { first.x, first.y, last.x + last.width - first.x, last.y + last.height - first.y };
}

RosterPlaces roster_places(const MenuView& view) {
    constexpr float kOldLeft = 34.f, kHouse = 199.f, kTop = 86.f, kApart = 8.f, kUnder = 468.f, kHigh = 122.f, kGroove = 20.f, kLeastOk = 120.f;
    constexpr std::size_t kColumns = RosterPlaces::kColumns;
    RosterPlaces places;
    places.left = std::round(std::max(kOldLeft, view.inset_left));
    places.right = std::round(view.width - std::max(kHouse, view.inset_right + kLeastOk + kApart));   // the house at the right is as it was
    places.name = { places.left + 72.f, 18.f, places.right - places.left - 144.f, 49.f };
    const float wide = std::floor((places.right - kGroove - places.left - 4.f) * .5f);
    for (std::size_t at = 0; at < places.slot.size(); ++at)
        places.slot[at] = { places.left + 4.f + float(at % kColumns) * wide, kTop + float(at / kColumns) * RosterPlaces::kPitch, wide, RosterPlaces::kPitch };
    const float button = std::floor((places.right - places.left - 3.f * kApart) * .25f);
    float x = places.left;
    for (Box* box : { &places.exit, &places.remove, &places.convert, &places.create }) {   // two between Delete and OK
        *box = { x, kUnder, button, kHigh };
        x += button + kApart;
    }
    places.ok = { places.right + kApart, kUnder, view.width - std::max(kMargin, view.inset_right) - places.right - kApart, kHigh };
    return places;
}

AskPlaces ask_places(const MenuView& view) {
    const float middle = view.width * .5f;
    AskPlaces places;
    places.window = in_middle(view, 158.f, 620.f, 270.f);
    places.words = in_middle(view, 176.f, 580.f, 140.f);
    places.no = { std::round(middle - 289.f), 326.f, 287.f, kButtonHigh };
    places.yes = { std::round(middle + 2.f), 326.f, 287.f, kButtonHigh };
    places.alone = in_middle(view, 326.f, 380.f, kButtonHigh);
    return places;
}

ColumnPlaces difficulty_places(const MenuView& view) { return column(view, in_middle(view, 100.f, 580.f, 396.f), 66.f, 187.f, 537.f, 95.f, 3); }
ColumnPlaces cinematics_places(const MenuView& view) { return column(view, in_middle(view, 0.f, 500.f, 600.f), 36.f, 55.f, 458.f, 71.f, 7); }

TypingPlaces typing_places(const MenuView& view, float keyboard) {
    TypingPlaces places;
    constexpr float kSecondHigh = 75.f, kNarrow = 138.f;
    // A keyboard higher than any known one presses them together.
    const float part = std::min(1.f, (keyboard - 2.f * kMargin) / (kTopHigh + kGap + kSecondHigh));
    const float high = std::round(kTopHigh * part), second = std::round(kSecondHigh * part);
    float left = view.side(), right = view.width - view.side();
    if (view.has_sides()) {
        places.exit = left_side(view, kMargin, high);
        places.ok = right_side(view, kMargin, high);
    } else {
        places.exit = { std::max(left, view.inset_left) + kMargin, kMargin, kNarrow, high };
        places.ok = { std::min(right, view.width - view.inset_right) - kMargin - kNarrow, kMargin, kNarrow, high };
        left = places.exit.x + kNarrow + kGap;
        right = places.ok.x - kGap;
    }
    places.field = { left, kMargin, right - left, high };
    const float below = kMargin + high + kGap, first = std::round((right - left - kGap) * .6f);
    places.first = { left, below, first, second };
    places.second = { left + first + kGap, below, right - left - first - kGap, second };
    return places;
}

TcpIpPlaces tcpip_places(const MenuView& view) { return { in_middle(view, 196.f, 500.f, 100.f), in_middle(view, 299.f, 500.f, 100.f) }; }
Box exit_place(const MenuView& view) { return typing_places(view).exit; }
Box ending_place(const MenuView& view) { return in_middle(view, 500.f, 230.f, kButtonHigh); }

int ListSlide::slide(float y, float pitch, int last) {
    constexpr float kStill = 14.f;
    if (std::abs(y - start_) > kStill) moved_ = true;
    return moved_ ? std::clamp(first_ + int(std::lround((start_ - y) / pitch)), 0, std::max(last, 0)) : first_;
}

bool ListSlide::release() {
    held_ = false;
    return !moved_;
}

}  // namespace d2d::client::touch
