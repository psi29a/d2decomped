// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/pages.hpp"

#include "input/touch/layout.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <initializer_list>
#include <ranges>

namespace d2d::client::touch {
namespace {

// The drawing's pixels, 2.4 to a logical unit, from the panel's left edge: what a page has, then the tabs, then the edge a cut-out may cover.
constexpr float kDrawn = 2.4f, kMargin = 40.f, kInner = 1400.f, kTabsAt = 1458.f, kTabWide = 260.f, kTabHigh = 272.f, kTabStep = 280.f, kTop = 24.f, kTall = 1440.f;
constexpr float kLeastPage = .72f;
constexpr float kBeside = .345f, kLeastBeside = .94f;         // of the screen left to the stick and the life globe, where the panel needn't go under that for it
constexpr float kLowPanel = .91f;                            // under this scale the skill tree needs more than its place
constexpr float kTreeWide = 318.f, kTreeHigh = 432.f;        // the game's own skill tree, never scaled

}  // namespace

Box PanelFrame::at(float x, float y, float width, float height) const {
    const float unit = scale / kDrawn;
    return { panel.x + x * unit, y * unit, width * unit, height * unit };
}

PanelFrame panel_frame(float left_edge, float least) {
    PanelFrame out;
    // A camera's cut-out on the right moves it all left, but for the panel's own margin.
    const float room = viewport_width - left_edge;
    const float most = viewport_width * (1.f - kBeside) * kDrawn / kPanelWide;
    const float scale = std::min({ 1.f, most >= kLeastBeside ? most : 1.f, room * kDrawn / kPanelWide, (room - safe_inset.right) * kDrawn / (kPanelWide - kPanelEdge), viewport_height * kDrawn / kTall });
    if (scale < least) return out;
    const float cut = std::max(0.f, safe_inset.right - kPanelEdge / kDrawn * scale), left = viewport_width - cut - kPanelWide * scale / kDrawn;
    out.scale = scale;
    out.panel = { left, 0.f, viewport_width - left, viewport_height };
    for (std::size_t tab = 0; tab < out.tabs.size(); ++tab) out.tabs[tab] = out.at(kTabsAt, kTop + float(tab) * kTabStep, kTabWide, kTabHigh);
    out.close = out.at(kTabsAt, kTop + float(out.tabs.size()) * kTabStep, kTabWide, kTabHigh);
    return out;
}

Box globe_beside(const PanelFrame& frame) {
    const auto globe = frame.at(-240, 1190, 200, 200);
    return globe.x > viewport_width * .25f ? globe : Box{};
}

Box PageLayout::box(PagePart part, int index) const {
    const auto found = std::ranges::find(parts, PageSpot{ part, index }, &Placed::spot);
    return found == parts.end() ? Box{} : found->box;
}

PageSpot PageLayout::spot(float x, float y) const {
    for (const auto& placed : std::views::reverse(parts))
        if (placed.box.contains(x, y)) return placed.spot;
    return {};
}

int PanelFrame::tab_at(float x, float y) const {
    if (!panel.contains(x, y) || x < tabs[0].x) return -1;
    int next = 0;
    for (std::size_t tab = 1; tab < tabs.size(); ++tab) if (y >= tabs[tab].y) next = int(tab);
    return y >= close.y ? int(tabs.size()) : next;
}

PageLayout page_layout(Page page) {
    PageLayout out;
    out.frame = panel_frame(0.f, kLeastPage);
    if (!out.fits()) return out;
    const auto add = [&](PagePart part, int index, float x, float y, float width, float height) { out.parts.push_back({ { part, index }, out.frame.at(x, y, width, height) }); };
    const auto one = [&](PagePart part, float x, float y, float width, float height) { add(part, 0, x, y, width, height); };
    out.parts.push_back({ { PagePart::Panel, 0 }, out.frame.panel });
    const auto& frame = out.frame;
    for (std::size_t tab = 0; tab <= frame.tabs.size(); ++tab) {      // the whole column is the tabs', out to the screen's edge
        const bool last = tab == frame.tabs.size();
        const float left = frame.tabs[0].x, top = tab == 0 ? 0.f : last ? frame.close.y : frame.tabs[tab].y;
        const float foot = last ? viewport_height : tab + 1 == frame.tabs.size() ? frame.close.y : frame.tabs[tab + 1].y;
        out.parts.push_back({ last ? PageSpot{ PagePart::Close, 0 } : PageSpot{ PagePart::Tab, int(tab) }, { left, top, frame.panel.x + frame.panel.width - left, foot - top } });
    }
    if (const auto globe = globe_beside(out.frame); globe.shown()) out.parts.push_back({ { PagePart::Globe, 0 }, globe });
    switch (page) {
        case Page::Skills:
            if (frame.scale < kLowPanel) {                    // 640 x 480: the tree is as large as ever, the rest beside it
                const float top = std::max(0.f, viewport_height - kTreeHigh) * .5f, tree = frame.panel.x + 8.f, left = tree + kTreeWide + 6.f, wide = frame.tabs[0].x - 6.f - left, half = (wide - 6.f) * .5f;
                const auto put = [&](PagePart part, float x, float y, float width, float height) { out.parts.push_back({ { part, 0 }, { left + x, top + y, width, height } }); };
                out.parts.push_back({ { PagePart::Tree, 0 }, { tree, top, kTreeWide, kTreeHigh } });
                put(PagePart::Words, 0, 0, wide, 160);
                put(PagePart::Planned, 0, 166, wide, 34);
                put(PagePart::Minus, 0, 206, half, half);
                put(PagePart::Plus, wide - half, 206, half, half);
                put(PagePart::Assign, 0, 212 + half, wide, 46);
                put(PagePart::Apply, 0, 264 + half, wide, 54);
                put(PagePart::Reset, 0, 324 + half, wide, 46);
                break;
            }
            // The tree as large as the game draws it, not the drawing's 1.1 times that; its words are wider for it.
            {
                const float drawn = kDrawn / frame.scale, tree = kTreeWide * drawn, left = kMargin + tree + 7.8f, wide = kMargin + kInner - left;
                one(PagePart::Tree, kMargin, 78, tree, kTreeHigh * drawn);
                one(PagePart::Words, left, kTop, wide, 760);
                one(PagePart::Minus, left, 792, 220, 220);
                one(PagePart::Planned, left + 228, 792, wide - 456, 220);
                one(PagePart::Plus, left + wide - 220, 792, 220, 220);
                one(PagePart::Assign, left, 1020, wide, 153);
            }
            one(PagePart::Apply, kMargin, 1184, 763, 232);
            one(PagePart::Reset, 811, 1184, 629, 232);
            break;
        case Page::Stats:
            one(PagePart::Who, kMargin, kTop, kInner, 120);
            one(PagePart::PointsLeft, kMargin, 152, 772, 120);
            for (int row = 0; row < 4; ++row) {
                const float down = 226.f * float(row);
                add(PagePart::Row, row, kMargin, 280 + down, 352, 218);
                add(PagePart::RowMinus, row, 400, 288 + down, 202, 202);
                add(PagePart::RowPlus, row, 610, 288 + down, 202, 202);
            }
            one(PagePart::Values, 820, 152, 620, 1024);
            one(PagePart::Apply, kMargin, 1184, 900, 232);
            one(PagePart::Reset, 948, 1184, 492, 232);
            break;
        case Page::More:
            for (int entry = 0; entry < int(MoreEntry::Count); ++entry)
                add(PagePart::Entry, entry, kMargin + 469.3f * float(entry % 3), kTop + 466.7f * float(entry / 3), 461.3f, 458.7f);
            break;
        case Page::Quests:
            one(PagePart::Back, kMargin, kTop, 290, 144);
            for (int act = 0; act < 5; ++act) add(PagePart::Act, act, 338.f + 222.f * float(act), kTop, 214, 144);
            for (int quest = 0; quest < 6; ++quest) add(PagePart::Quest, quest, kMargin + 469.3f * float(quest % 3), 176.f + 324.f * float(quest / 3), 461.3f, 316);
            one(PagePart::Told, kMargin, 824, kInner, 400);
            one(PagePart::Again, kMargin, 1232, kInner, 184);
            break;
        case Page::Waypoint:
            for (int act = 0; act < 5; ++act) add(PagePart::Act, act, kMargin + 281.6f * float(act), kTop, 273.6f, 152);
            for (int place = 0; place < kPlaces; ++place) add(PagePart::Place, place, kMargin + 704.f * float(place / 5), 184.f + 248.f * float(place % 5), 696, 240);   // down, then across, in the game's order
            break;
        case Page::Party:
            one(PagePart::Own, kMargin, kTop, kInner, 180);
            for (int row = 0; row < kMembers; ++row) {
                const float top = 212.f + 248.f * float(row);
                add(PagePart::Member, row, kMargin, top, kInner, 240);
                add(PagePart::Join, row, 614, top + 20, 270, 200);
                add(PagePart::Loot, row, 892, top + 20, 260, 200);
                add(PagePart::Hostile, row, 1160, top + 20, 260, 200);
            }
            one(PagePart::Say, kMargin, 1204, kInner, 212);
            break;
        default: break;
    }
    return out;
}

namespace {
// A window's left edge: in the screen's middle, or as near as the safe area lets it.
float across_middle(float width) {
    const float first = safe_inset.left + 6.f;
    return std::round(std::clamp((viewport_width - width) * .5f, first, std::max(first, viewport_width - safe_inset.right - 6.f - width)));
}
} // namespace

TalkWindow talk_window(int choices, int name_lines) {
    TalkWindow out;
    const int rows = std::max(1, (choices + 1) / 2);
    const float name = 44.f + 24.f * float(std::max(0, name_lines - 1)), around = 20.f + name + 6.f + 18.f;
    const float room = viewport_height - safe_inset.top - safe_inset.bottom - 12.f - around;
    const float high = std::min(rows > 2 ? 82.f : 100.f, room / float(rows) - 5.f);   // 9 mm is 75
    const float width = std::min(560.f, viewport_width - safe_inset.left - safe_inset.right - 12.f), half = (width - 50.f - 4.f) * .5f, tall = around + float(rows) * (high + 5.f);
    const float left = across_middle(width), top = std::round(std::max(safe_inset.top + 6.f, std::min((viewport_height - tall) * .87f, viewport_height - safe_inset.bottom - 6.f - tall)));
    out.window = { left, top, width, tall };
    out.name = { left + 25.f, top + 20.f, width - 50.f, name };
    for (int choice = 0; choice < choices; ++choice)
        out.choices.push_back({ left + 25.f + float(choice % 2) * (half + 4.f), top + 20.f + name + 6.f + float(choice / 2) * (high + 5.f), choices == 1 ? width - 50.f : half, high });
    return out;
}

SpeechWindow speech_window() {
    const float width = std::min(833.f, viewport_width - safe_inset.left - safe_inset.right - 12.f), high = std::min(525.f, viewport_height - safe_inset.top - safe_inset.bottom - 12.f);
    const float left = across_middle(width), top = std::round(safe_inset.top + (viewport_height - safe_inset.top - safe_inset.bottom - high) * .5f);
    return { { left, top, width, high }, { left + 25.f, top + 22.f, width - 50.f, 46.f }, { left + 25.f, top + 72.f, width - 50.f, high - 175.f }, { left + (width - 275.f) * .5f, top + high - 94.f, 275.f, 71.f } };
}

AskWindow ask_window(bool over_page, float larger) {
    const float left = std::round(viewport_width * .5f - 229.2f * larger), top = std::round(over_page ? viewport_height * .305f : viewport_height - safe_inset.bottom - 283.3f * larger);
    const auto box_at = [&](float x, float y, float width, float height) { return Box{ left + x * larger, top + y * larger, width * larger, height * larger }; };
    return { box_at(0, 0, 458.3f, 179.2f), box_at(23.4f, 20.8f, 411.7f, 68.3f), box_at(29.2f, 98.3f, 191.7f, 58.3f), box_at(237.5f, 98.3f, 191.7f, 58.3f) };
}

ChatLine chat_line() {
    const float width = std::min(660.f, viewport_width - 260.f), left = std::round((viewport_width - width) * .5f), top = safe_inset.top + 8.f;
    return { { left, top, width, 100.f }, { left + 18.f, top + 19.f, width - 176.f, 62.f }, { left + width - 146.f, top + 19.f, 128.f, 62.f } };
}

Box death_button() {
    constexpr float kWide = 375.f, kHigh = 108.f;
    return { std::round((viewport_width - kWide) * .5f), std::round(viewport_height * .625f), kWide, kHigh };
}

ArrangeWindow arrange_window() {
    const auto place = arrange_place();
    const auto box_at = [&](float x, float y, float width, float height) { return Box{ place.x + x, place.y + y, width, height }; };
    constexpr float kFirst = 23.3f, kNext = 152.3f, kWide = 148.9f;
    ArrangeWindow out;
    out.window = place;
    out.words = box_at(kFirst, 19.2f, 453.3f, 41.7f);
    for (std::size_t way = 0; way < out.ways.size(); ++way) out.ways[way] = box_at(kFirst + float(way) * kNext, 64.2f, kWide, 55.8f);
    out.smaller = box_at(kFirst, 123.3f, kWide, 55.8f);
    out.larger = box_at(kFirst + kNext, 123.3f, kWide, 55.8f);
    out.remove = box_at(kFirst + 2 * kNext, 123.3f, kWide, 55.8f);
    out.undo = box_at(kFirst, 182.5f, kWide, 62.5f);
    out.standard = box_at(kFirst + kNext, 182.5f, kWide, 62.5f);
    out.done = box_at(kFirst + 2 * kNext, 182.5f, kWide, 62.5f);
    return out;
}

} // namespace d2d::client::touch
