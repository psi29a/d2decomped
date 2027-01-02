// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/barter.hpp"

#include "input/touch/bag.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"

#include <algorithm>
#include <cmath>
#include <span>
#include <utility>

namespace d2d::client::touch {
namespace {

constexpr float kWide = 1450.f;                              // the drawing's pixels: their panel
constexpr float kTop = 24.f, kHigh = 1440.f;
constexpr float kLeast = .7f;                                // as the bag's own

PanelFrame frame_of(const BagLayout& bag, const Box& panel) {
    PanelFrame frame;
    frame.scale = bag.scale;
    frame.panel = panel;
    return frame;
}

} // namespace

BagLayout barter_bag() {
    const float room = viewport_width - safe_inset.left, cut = safe_inset.right;
    const float scale = std::min({ 1.f, room * 2.4f / (kWide + kPanelWide), (room - cut) * 2.4f / (kWide + kPanelWide - kPanelEdge) });
    if (scale < kLeast) return {};
    BagLayout out = bag_layout(viewport_width - std::max(kPanelWide * scale / 2.4f, (kPanelWide - kPanelEdge) * scale / 2.4f + cut));
    if (!out.fits()) return out;
    out.worn = out.fill = out.life = {};
    out.sets = {};
    out.belt = {};
    out.slots = {};
    out.gold = frame_of(out, out.panel).at(1028, kTop, 412, 150);
    // Smaller than drawn, it's in the middle of the screen's height.
    const float down = std::max(0.f, viewport_height - kHigh * out.scale / 2.4f) * .5f;
    for (Box* box : { &out.gold, &out.grid, &out.close }) box->y += down;
    for (auto& tab : out.tabs) tab.y += down;
    return out;
}

BarterLayout barter_layout(const BagLayout& bag) {
    BarterLayout out;
    if (!bag.fits()) return out;
    const float wide = kWide * bag.scale / 2.4f;
    const auto right = frame_of(bag, bag.panel), left = frame_of(bag, { bag.panel.x - wide, 0.f, wide, viewport_height });
    out.panel = left.panel;
    out.cell = bag.cell;
    out.heading = left.at(25, 24, 1400, 150);
    out.theirs = left.at(25, 184, 1400, 560);
    out.answer = left.at(25, 752, 1400, 96);
    out.accept = left.at(25, 856, 1400, 320);
    out.cancel = left.at(25, 1184, 1400, 232);
    out.own = right.at(40, 24, 980, 150);
    out.ours = right.at(40, 184, 1400, 560);
    out.told = right.at(40, 752, 1400, 96);
    const float down = bag.gold.y - right.at(0, kTop, 1, 1).y;
    for (Box* box : { &out.heading, &out.theirs, &out.answer, &out.accept, &out.cancel, &out.own, &out.ours, &out.told }) box->y += down;
    return out;
}

BagSpot barter_spot(const BarterLayout& barter, float x, float y) {
    if (!barter.shown()) return {};
    const auto square = [&](const Box& offer) { return std::min(int((y - offer.y) / barter.cell), kBagRows - 1) * kBagColumns + std::min(int((x - offer.x) / barter.cell), kBagColumns - 1); };
    if (barter.ours.contains(x, y)) return { BagPart::Offer, square(barter.ours) };
    if (barter.theirs.contains(x, y)) return { BagPart::TheirOffer, square(barter.theirs) };
    if (barter.accept.contains(x, y)) return { BagPart::OfferAccept };
    if (barter.cancel.contains(x, y)) return { BagPart::OfferCancel };
    return { barter.panel.contains(x, y) ? BagPart::Barter : BagPart::None };
}

std::pair<int, int> offer_cell(const BarterLayout& barter, float x, float y, int columns, int rows) {
    BagLayout squares;
    squares.grid = barter.ours;
    squares.cell = barter.cell;
    return bag_cell(squares, x, y, columns, rows);
}

bool offer_free(std::span<const OfferPlace> taken, const OfferPlace& wanted) {
    if (wanted.column < 0 || wanted.row < 0 || wanted.column + wanted.width > kBagColumns || wanted.row + wanted.height > kBagRows) return false;
    return std::ranges::none_of(taken, [&](const OfferPlace& other) {
        return other.column < wanted.column + wanted.width && wanted.column < other.column + other.width
            && other.row < wanted.row + wanted.height && wanted.row < other.row + other.height;
    });
}

std::pair<int, int> offer_room(std::span<const OfferPlace> taken, int width, int height) {
    for (int row = 0; row + height <= kBagRows; ++row)
        for (int column = 0; column + width <= kBagColumns; ++column)
            if (offer_free(taken, { column, row, width, height })) return { column, row };
    return { -1, -1 };
}

AskWindow barter_ask(bool ours) {
    if (ours) {
        auto window = ask_window(false);
        window.no = { window.words.x, window.no.y, window.words.width, window.no.height };
        window.yes = {};
        return window;
    }
    // In the middle, or clear of the right thumb's buttons where that's narrow.
    const float left = std::round(std::max(safe_inset.left + 4.f, std::min(viewport_width * .5f - 291.f, viewport_width - safe_inset.right - 842.f))), top = std::round(viewport_height * .343f);
    const auto box_at = [&](float x, float y, float width, float height) { return Box{ left + x, top + y, width, height }; };
    return { box_at(0, 0, 582, 184), box_at(22, 22, 538, 54), box_at(22, 82, 266, 83), box_at(294, 82, 266, 83) };
}

} // namespace d2d::client::touch
