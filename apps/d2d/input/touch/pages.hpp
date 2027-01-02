// SPDX-License-Identifier: GPL-3.0-or-later
// The half-screen stone panel's pages for thumbs: where their parts are. docs/design/controller-touch.md "The pages".
#pragma once

#include "input/touch/layout.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace d2d::client::touch {

enum class Page : std::uint8_t { None, Bag, Skills, Stats, More, Quests, Waypoint, Party };
/** The tabs down the right side, in order; the later pages are under More. */
inline constexpr std::array kTabs{ Page::Bag, Page::Skills, Page::Stats, Page::More };
inline constexpr int kPlaces = 9, kMembers = 4;                          // rows of the waypoint, of the party under the hero's own

/** A page's panel in the drawing's pixels, 2.4 to a logical unit, and the edge of it that a cut-out may cover. */
inline constexpr float kPanelWide = 1740.f, kPanelEdge = 22.f;

/** What every page has: the panel against the screen's right edge, its tabs and its X. */
struct PanelFrame {
    float scale = 0.f;                                       // to the size drawn for a Galaxy S24 Ultra; 0: no room for it
    Box panel{}, close{};
    std::array<Box, kTabs.size()> tabs{};

    [[nodiscard]] bool fits() const { return scale > 0.f; }
    /** A rectangle in the drawing's pixels (3120 x 1440), from the panel's left edge. */
    [[nodiscard]] Box at(float x, float y, float width, float height) const;
    /** The tab a point is on, or beside in their column; tabs.size() for the X, -1 off it. */
    [[nodiscard]] int tab_at(float x, float y) const;
};

/** The life globe over the game, by a panel's left side; none where that's the stick's. */
[[nodiscard]] Box globe_beside(const PanelFrame& frame);

/** Right of `left_edge`; none where it would be under `least` of the size drawn. */
[[nodiscard]] PanelFrame panel_frame(float left_edge, float least);

enum class PagePart : std::uint8_t {
    None, Panel, Tab, Close, Globe,
    Tree, Words, Minus, Planned, Plus, Assign,                                     // Skills
    Who, PointsLeft, Row, RowMinus, RowPlus, Values,                               // Stats, a row by its place
    Apply, Reset,                                                                  // both
    Entry,                                                                         // More, by MoreEntry
    Back, Act, Quest, Told, Again,                                                 // Quests
    Place,                                                                         // Waypoint, by row; its acts are Act
    Own, Member, Join, Loot, Hostile, Say, Send,                                   // Party, by row
    Yes, No, Way, Smaller, Larger, Add, Remove, Undo, Standard, Done,                                 // the windows
};
/** What More leads to. */
enum class MoreEntry : std::uint8_t { Quests, Map, Party, Mercenary, SkillButtons, MoveButtons, Options, Help, SaveExit, Count };

struct PageSpot {
    PagePart part = PagePart::None;
    int index = 0;
    bool operator==(const PageSpot&) const = default;
};

struct PageLayout {
    struct Placed { PageSpot spot; Box box; };
    PanelFrame frame;
    std::vector<Placed> parts;                               // of two over each other, the later one is on top

    [[nodiscard]] bool fits() const { return frame.fits(); }
    [[nodiscard]] Box box(PagePart part, int index = 0) const;   // an empty one: it isn't there
    [[nodiscard]] PageSpot spot(float x, float y) const;
};

/** A question's window: two lines in a black box over its two answers, the one meant at the left. */
struct AskWindow { Box window{}, words{}, yes{}, no{}; };
/** In the fight, low between the thumbs; over a page, in the middle. `larger`: all of it, by that much. */
[[nodiscard]] AskWindow ask_window(bool over_page, float larger = 1.f);
/** The window that moves the buttons: `ways` are the second skills' three. */
struct ArrangeWindow { Box window{}, words{}, smaller{}, larger{}, remove{}, undo{}, standard{}, done{}; std::array<Box, 3> ways{}; };
/** The chat line typed from the fight. */
struct ChatLine {
    Box window{}, say{}, send{};
};
[[nodiscard]] ChatLine chat_line();
/** The death screen's Continue, where no thumb rests in a fight. */
[[nodiscard]] Box death_button();
[[nodiscard]] ArrangeWindow arrange_window();
/** What an NPC offers: a stone window with the name over two columns of buttons, lower where there are many. */
struct TalkWindow { Box window{}, name{}; std::vector<Box> choices; };
[[nodiscard]] TalkWindow talk_window(int choices, int name_lines);

/** What an NPC says: their name, a page of large words over the game, a button to skip it. */
struct SpeechWindow { Box window{}, name{}, words{}, skip{}; };
[[nodiscard]] SpeechWindow speech_window();

/** Any page but the bag's (bag.hpp). */
[[nodiscard]] PageLayout page_layout(Page page);

/** One finger on a button: it does its work when it's let go on the same one. */
template <class Spot>
struct ButtonPress {
    std::int64_t finger = -1;
    Spot spot{};
    bool inside = false;                                     // the finger is on it still
    [[nodiscard]] bool on(const Spot& other) const { return finger != -1 && inside && spot == other; }
    [[nodiscard]] bool owns(std::int64_t other) const { return finger != -1 && finger == other; }
};
using PagePress = ButtonPress<PageSpot>;

} // namespace d2d::client::touch
