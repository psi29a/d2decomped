// SPDX-License-Identifier: GPL-3.0-or-later
// A trade with another player under thumbs: your offer over your bag, theirs beside it. docs/design/controller-touch.md "A trade".
#pragma once

#include "input/touch/bag.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"

#include <span>
#include <utility>

namespace d2d::client::touch {

struct BarterLayout {
    Box panel{}, heading{}, theirs{}, answer{}, accept{}, cancel{};   // the panel left of the bag's
    Box own{}, ours{}, told{};                               // over the bag's squares: the words beside the gold, the offer, a line
    float cell = 0.f;

    [[nodiscard]] bool shown() const { return cell > 0.f; }
    /** A place in either offer, `theirs` or `ours`. */
    [[nodiscard]] Box cells(const Box& offer, int column, int row, int width, int height) const {
        return { offer.x + float(column) * cell, offer.y + float(row) * cell, float(width) * cell, float(height) * cell };
    }
};

/** What's in an offer, by its squares. */
struct OfferPlace { int column = 0, row = 0, width = 1, height = 1; };

/** The bag's panel while a trade is on: its squares and the gold offered. Doesn't fit where there's no room for the other panel too. */
[[nodiscard]] BagLayout barter_bag();
[[nodiscard]] BarterLayout barter_layout(const BagLayout& bag);
/** `index` in an offer: ten times the row, and the column. */
[[nodiscard]] BagSpot barter_spot(const BarterLayout& barter, float x, float y);
/** Where an item held by its middle would go in your offer. */
[[nodiscard]] std::pair<int, int> offer_cell(const BarterLayout& barter, float x, float y, int columns, int rows);
[[nodiscard]] bool offer_free(std::span<const OfferPlace> taken, const OfferPlace& wanted);
/** The first free place for one that size, a row after a row; -1, -1: none. */
[[nodiscard]] std::pair<int, int> offer_room(std::span<const OfferPlace> taken, int width, int height);
/** Someone asks to trade; or, `ours`, you've asked and may only take it back: low, out of the way. */
[[nodiscard]] AskWindow barter_ask(bool ours);

} // namespace d2d::client::touch
