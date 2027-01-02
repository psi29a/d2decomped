// SPDX-License-Identifier: GPL-3.0-or-later
// Where the menus outside a game have their buttons for a finger: beside the 800 x 600 picture where the screen is wider,
// Exit always at the top left, what's typed in at the top, clear of the phone's own keyboard.
#pragma once

#include "input/touch/layout.hpp"

#include <array>
#include <cstdint>

namespace d2d::client::touch {

inline constexpr float kMenuWide = 800.f, kMenuHigh = 600.f;

/** The screen a menu is on: how wide, and what its corners or camera take from the sides. */
struct MenuView {
    float width = kMenuWide, inset_left = 0.f, inset_right = 0.f;
    [[nodiscard]] float side() const { return (width - kMenuWide) * .5f; }
    /** Room for a button beside the picture. */
    [[nodiscard]] bool has_sides() const;
};

/** Choosing a character (35A): the old screen as wide as this one, its window from `left` to `right` and its buttons under it. */
struct RosterPlaces {
    static constexpr int kColumns = 2;
    static constexpr int kSlots = 8;
    static constexpr float kPitch = 93.f;                    // from one row to the next
    float left = 0.f, right = 0.f;
    Box name, exit, remove, convert, create, ok;
    std::array<Box, kSlots> slot{};
    [[nodiscard]] int slot_at(float x, float y) const;       // -1: none
    [[nodiscard]] Box list() const;                          // all the slots
};
[[nodiscard]] RosterPlaces roster_places(const MenuView& view);

/** A question with two answers, or what's told with one. */
struct AskPlaces { Box window, words, no, yes, alone; };
[[nodiscard]] AskPlaces ask_places(const MenuView& view);

/** A window with a heading and a column of buttons. */
struct ColumnPlaces { Box window, heading; std::array<Box, 7> entry{}; };
[[nodiscard]] ColumnPlaces difficulty_places(const MenuView& view);
[[nodiscard]] ColumnPlaces cinematics_places(const MenuView& view);

/** What's typed, along the top: a new character's name and its two ticks, or an address. Whole over `keyboard`, the top of the phone's own. */
struct TypingPlaces { Box exit, ok, field, first, second; };
[[nodiscard]] TypingPlaces typing_places(const MenuView& view, float keyboard = kMenuHigh);

struct TcpIpPlaces { Box host, join; };
[[nodiscard]] TcpIpPlaces tcpip_places(const MenuView& view);
[[nodiscard]] Box exit_place(const MenuView& view);
[[nodiscard]] Box ending_place(const MenuView& view);

/** A finger on a list: a tap picks, a slide scrolls it by rows. */
class ListSlide {
public:
    void press(float y, int first) { held_ = true; moved_ = false; start_ = y; first_ = first; }
    /** The first row shown now; `last` is the furthest. */
    [[nodiscard]] int slide(float y, float pitch, int last);
    /** Let go: true for a tap. */
    [[nodiscard]] bool release();
    [[nodiscard]] bool held() const { return held_; }
    void clear() { held_ = false; }

private:
    bool held_ = false, moved_ = false;
    float start_ = 0.f;
    int first_ = 0;
};

}  // namespace d2d::client::touch
