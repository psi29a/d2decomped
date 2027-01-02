// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/controls.hpp"

#include "input/touch/layout.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>

namespace d2d::client::touch {
namespace {

// The drawing's pixels, 2.4 to a logical unit, from the content's left edge and the screen's top.
constexpr float kDrawn = 2.4f, kWide = 2000.f, kGap = 8.f, kCorners = 400.f;   // Map and Back at the top right
constexpr float kFirstBox = 945.f, kSecondBox = 1481.f, kBoxWide = 495.f, kBoxIn = 16.f;

}  // namespace

ControlsPlaces controls_places(int tabs) {
    ControlsPlaces out;
    const float unit = viewport_height / 600.f / kDrawn;
    const float room = viewport_width - safe_inset.right - kCorners * unit;
    const float width = std::min(kWide * unit, room - safe_inset.left - kGap);
    const float left = std::round(std::max(safe_inset.left + kGap, std::min((viewport_width - width) * .5f, room - width)));
    const auto box_at = [&](float x, float y, float wide, float high) { return Box{ left + x * width / kWide, y * unit, wide * width / kWide, high * unit }; };
    const auto across = [&](int which, int count, float y, float high) {
        const float wide = (kWide - float(count - 1) * kGap) / float(count);
        return box_at(float(which) * (wide + kGap), y, wide, high);
    };
    out.title = box_at(0, 14, kWide, 108);
    out.tab_count = std::clamp(tabs, 2, int(out.tabs.size()));
    for (int tab = 0; tab < out.tab_count; ++tab) out.tabs[std::size_t(tab)] = across(tab, out.tab_count, 128, 180);
    for (std::size_t link = 0; link < out.links.size(); ++link) out.links[link] = box_at(0, 350 + float(link) * 300, kWide, 284);
    for (std::size_t line = 0; line < out.lines.size(); ++line) out.lines[line] = box_at(0, 380 + float(line) * 180, kWide, 176);
    out.pitch = 180 * unit;
    out.list = box_at(0, 380, kWide, 180 * float(ControlsPlaces::kLines) - 4);
    out.bar = box_at(kWide, 380, 80, 896);
    for (int foot = 0; foot < 3; ++foot) out.foot[std::size_t(foot)] = across(foot, 3, 1282, 146);
    return out;
}

Box ControlsPlaces::key(int line, int column, bool both) const {
    if (line < 0 || line >= kLines) return {};
    const auto& whole = lines[std::size_t(line)];
    const float unit = whole.width / kWide, inset = kBoxIn * whole.height / 176.f;
    const float from = both || column == 0 ? kFirstBox : kSecondBox, until = both || column == 1 ? kSecondBox + kBoxWide : kFirstBox + kBoxWide;
    return { whole.x + from * unit, whole.y + inset, (until - from) * unit, whole.height - 2 * inset };
}

ControlsSpot ControlsPlaces::spot(float x, float y, bool list_up) const {
    for (int tab = 0; tab < tab_count; ++tab) if (tabs[std::size_t(tab)].contains(x, y)) return { ControlsPart::Tab, tab };
    if (!list_up) {
        for (std::size_t link = 0; link < links.size(); ++link) if (links[link].contains(x, y)) return { ControlsPart::Link, int(link) };
        return {};
    }
    for (std::size_t button = 0; button < foot.size(); ++button) if (foot[button].contains(x, y)) return { ControlsPart::Foot, int(button) };
    if (bar.contains(x, y)) return { ControlsPart::Bar };
    if (!list.contains(x, y)) return {};
    const int line = std::clamp(int((y - list.y) / pitch), 0, kLines - 1);
    // A box takes a finger over the whole of its line's height, and half the way to the other.
    const float second = (key(line, 0).x + key(line, 0).width + key(line, 1).x) * .5f;
    return { ControlsPart::Line, line, x < key(line, 0).x ? -1 : x < second ? 0 : 1 };
}

int ControlsPlaces::first_at(float y, int rows) const {
    const int last = std::max(rows - kLines, 0);
    return std::clamp(int(std::lround((y - bar.y) / bar.height * float(rows) - float(kLines) * .5f)), 0, last);
}

}  // namespace d2d::client::touch
