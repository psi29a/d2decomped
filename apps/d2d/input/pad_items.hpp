// SPDX-License-Identifier: GPL-3.0-or-later
// What a pad keeps about the item screens between frames (session/pad_panels.cpp).
#pragma once

#include "game_api.hpp"
#include "input/hold_confirm.hpp"
#include "input/pad_glyph.hpp"
#include "input/pad_snap.hpp"

#include <protocol.hpp>

#include <array>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {

// An item on its way through the hand: once `item` is held, `next` goes;
// with `stow`, what comes off into the hand then goes in the bag.
struct PadChore {
    int item = -1;
    std::optional<Command> next;
    bool stow = false;
    int quantity = 0;                             // the stack in the hand when `next` went
    std::uint32_t until = 0;                      // given up after this (now_ms)
};

// A potion lifted from the bag to pick its place in the belt: where it was, and where the pad was.
struct PadBelting {
    int item = -1, column = 0, row = 0, from_x = 0, from_y = 0;
    std::uint32_t until = 0;                      // not in the hand by then: refused
    bool lifted = false;
};

// A question the bar asks: the confirm button sends the commands, anything else drops it.
struct PadAsk {
    std::string text;
    std::vector<Command> commands;
};

// The item screens, each with its own place for the cursor.
enum PadScreen { kPadNone, kPadBag, kPadStash, kPadCube, kPadStore, kPadMerc, kPadCharacter, kPadTrade };

// Where the Move button sends an item: an item page, kPadToMerc, or -1 nowhere.
inline constexpr int kPadToMerc = 100;

// LB / RB's screens, left to right: ClientSession::pad_panel's number and its name.
struct PadTab { int panel = 0; std::string_view name; };
inline constexpr PadTab kPadTabs[] = { { 0, "Party" }, { 1, "Quest Log" }, { 2, "Character" }, { 3, "Inventory" }, { 6, "Mercenary" }, { 4, "Skill Tree" }, { 7, "Help" }, { 5, "Game Menu" } };
inline constexpr int kPadFirstPanel = 3, kPadGameMenu = 5;   // Start's first, and the one it never comes back to
struct PadSend { int panel = -1; std::string_view words; };

struct PadItems {
    std::pair<int, int> cursor{};                 // this frame's
    int screen = 0;                               // the PadScreen `side_at` is about
    std::array<std::pair<int, int>, 3> side_at{}; // where the cursor last was on each SnapSide
    std::array<std::pair<int, int>, 8> place{};   // and on each screen (pad_screen), for when it opens again
    int compare = 0;                              // Compare: 0 off, 1 the first worn item it could replace, 2 the other
    std::vector<int> marked;                      // bag items marked to sell together, by id
    PadChore chore;
    PadBelting belting;
    std::optional<PadAsk> ask;
    bool side_down = false, side_edge = false;    // the Move / Drop / Buy button (main sets them)
    hold_confirm::Hold side_hold;
    bool stick_down = false, stick_edge = false;  // the left stick's click: repair, or the stash's Send all
    hold_confirm::Hold repair_hold, stow_hold;
    std::vector<int> stowing;                     // bag items on their way to the stash, the next one last
    int stowed = 0, no_room = 0;                  // and how it has gone so far
    pad::HoldRing ring;                           // the hold being timed, for the bar
    std::vector<std::string> bar;                 // the action bar's prompts, left to right
    std::string note;                             // why the last press did nothing, until note_until
    std::uint32_t note_until = 0;
    int leaving = -1, leaving_x = 0, leaving_y = 0;   // an item sold or sent off: the cursor goes to the next one
    std::uint32_t leaving_until = 0;
    pad::SnapSide leaving_side = pad::SnapSide::Bag;
};

}  // namespace d2d::client
