// SPDX-License-Identifier: GPL-3.0-or-later
// The bag for thumbs: where its parts are, and what a touch on it means. docs/design/controller-touch.md "The bag".
#pragma once

#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <span>
#include <utility>

namespace d2d::client::touch {

enum class BagPart : std::uint8_t { None, Panel, Tab, Close, Worn, Slot, Set, Belt, Fill, Gold, Cell, Life, Side, SideClose, SideGold, SideCell, Transmute, StashAll,
                                    Work, WorkSlot, WorkDo, WorkCancel,                               // an NPC's service on an item, beside the bag
                                    Merc, MercValues, MercPotion,                                     // the mercenary's page, a body slot's index
                                    Shop, ShopTab, ShopClose, ShopCell, Repair, RepairAll, Gamble, Several, Turn,   // a store's; Turn: 0 the shop, 1 the bag
                                    Barter, Offer, TheirOffer, OfferAccept, OfferCancel };            // a trade with another player (barter.hpp)

/** What's under a point; `index` is a tab (kTabs), a body slot (d2s numbers, 11 and 12 the other set's), a weapon set (0 is I) or a belt column. */
struct BagSpot {
    BagPart part = BagPart::None;
    int index = -1;
    bool operator==(const BagSpot&) const = default;
};

inline constexpr int kBagColumns = 10, kBagRows = 4, kBodySlots = 12;

struct BagLayout {
    float scale = 0.f;                                       // to the size drawn for a Galaxy S24 Ultra; 0: no room for it
    float cell = 0.f;
    Box panel{}, close{}, worn{}, fill{}, gold{}, grid{}, life{};
    std::array<Box, kTabs.size()> tabs{};
    std::array<Box, 4> sets{};                               // I and II over the weapon, then over the shield
    bool second = false;                                     // II is in hand; the other set has no place of its own but its numbers
    std::array<Box, kBodySlots + 1> slots{};                 // by body slot; 0 isn't one
    std::array<Box, 4> belt{};
    bool merc = false;                                       // the mercenary's: `worn` and `slots` are its
    Box who{}, values{}, potion{};

    [[nodiscard]] bool fits() const { return scale > 0.f; }
};

/** The stash or the cube, a second panel left of the bag's; `gold` is the stash's, `transmute` the cube's. */
struct SideLayout {
    float cell = 0.f;
    int columns = 0, rows = 0;
    Box panel{}, close{}, gold{}, grid{}, transmute{}, all{};   // `close`: the cube's; `all`: the stash's Stash all

    [[nodiscard]] bool shown() const { return columns > 0; }
    [[nodiscard]] Box cells(int column, int row, int width, int height) const {
        return { grid.x + float(column) * cell, grid.y + float(row) * cell, float(width) * cell, float(height) * cell };
    }
};

/** Beside the bag, the window an item goes in for an NPC's service or an object. */
struct WorkLayout {
    Box panel{}, title{}, slot{}, words{}, act{}, cancel{};

    [[nodiscard]] bool shown() const { return panel.shown(); }
};

/** A store: left of the bag, or in its place where there's no room for both (`alone`, and the buttons that turn from one to the other). */
struct ShopLayout {
    static constexpr int kSquares = 10;

    float cell = 0.f;
    bool alone = false;
    Box panel{}, close{}, grid{}, repair{}, repair_all{}, gamble{}, several{};   // `close`: only alone; beside it the bag's does
    std::array<Box, 4> tabs{};
    std::array<Box, 2> turn{};

    [[nodiscard]] bool shown() const { return cell > 0.f; }
    [[nodiscard]] Box cells(int column, int row, int width, int height) const {
        return { grid.x + float(column) * cell, grid.y + float(row) * cell, float(width) * cell, float(height) * cell };
    }
};

/** The gold window's parts: `act` drops or puts in, `other` takes out at the stash. */
struct GoldWindow { Box window{}, minus{}, amount{}, plus{}, half{}, all{}, act{}, other{}, cancel{}; float title = 0.f; };

/** The bag against the screen's right edge, right of `left_edge`: smaller where it must be, none where it would be too small. */
[[nodiscard]] BagLayout bag_layout(float left_edge, bool second = false);
/** The same panel with the mercenary's gear over the bag; `shield`: a fourth slot, for one that has a shield. */
[[nodiscard]] BagLayout merc_layout(bool shield);
/** Where the bag starts beside a store; 0: they don't both fit. */
[[nodiscard]] float bag_edge_at_shop();
[[nodiscard]] ShopLayout shop_layout(const BagLayout& bag);
[[nodiscard]] BagSpot shop_spot(const ShopLayout& shop, float x, float y);
[[nodiscard]] BagSpot bag_spot(const BagLayout& layout, float x, float y);
[[nodiscard]] SideLayout side_layout(const BagLayout& bag, int columns, int rows, bool cube);
[[nodiscard]] BagSpot side_spot(const SideLayout& side, float x, float y);
/** None where the bag leaves it too little room. */
[[nodiscard]] WorkLayout work_layout(const BagLayout& bag);
[[nodiscard]] BagSpot work_spot(const WorkLayout& work, float x, float y);
[[nodiscard]] GoldWindow gold_window(const BagLayout& bag, bool stash);
/** The top of a card `high` tall with its middle at `middle`: under `clear_of` where there's room, and always between `highest` and `lowest`. */
[[nodiscard]] float card_top(float middle, float high, float clear_of, float highest, float lowest);
/** The grid's cell for a `columns` x `rows` item held by its middle, kept whole on the grid. */
[[nodiscard]] std::pair<int, int> bag_cell(const BagLayout& layout, float x, float y, int columns, int rows);
[[nodiscard]] std::pair<int, int> side_cell(const SideLayout& side, float x, float y, int columns, int rows);
/** Where a carried item of `size` squares is shown: under the finger at (x, y) and a little up, larger so that it's seen round it; `grown`, 0 to 1, as it's lifted. */
[[nodiscard]] Box carried_box(float x, float y, std::pair<int, int> size, float cell, float grown = 1.f);
/** Of `slots`, the one a point is on or just beside, or a hand's on its set's numbers; -1 with none. */
[[nodiscard]] int nearest_slot(const BagLayout& layout, float x, float y, std::span<const int> slots);
/** How much one press of gold's plus or minus moves: a round tenth, more or less, of what there is. */
[[nodiscard]] std::int64_t gold_step(std::int64_t most);

/** One finger on an item or on the game beside the bag. */
struct BagPress {
    static constexpr std::uint32_t kQuickMs = 320;

    std::int64_t finger = -1;
    int item = -1;                                           // by id; -1: the game's or a button's
    BagSpot from;
    float start_x = 0, start_y = 0, x = 0, y = 0;
    std::uint32_t since = 0;
    std::uint32_t lifted = 0;                                // when it became a drag
    bool dragging = false;

    void begin(std::int64_t owner, int item_id, BagSpot spot, float at_x, float at_y, std::uint32_t now) { *this = { owner, item_id, spot, at_x, at_y, at_x, at_y, now, now, false }; }
    /** True once, as the press becomes a drag. */
    bool move(float at_x, float at_y);
    [[nodiscard]] bool quick(std::uint32_t now) const { return !dragging && now - since <= kQuickMs; }
    [[nodiscard]] bool owns(std::int64_t other) const { return finger != -1 && finger == other; }
    void clear() { *this = {}; }
};

/** Two quick taps on the same item. */
class DoubleTap {
public:
    bool tap(int item, std::uint32_t now) {
        const bool second = item >= 0 && item == item_ && now - last_ <= BagPress::kQuickMs;
        item_ = second ? -1 : item;
        last_ = now;
        return second;
    }

private:
    int item_ = -1;
    std::uint32_t last_ = 0;
};

} // namespace d2d::client::touch
