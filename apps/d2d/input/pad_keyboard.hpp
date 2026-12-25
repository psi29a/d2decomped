// SPDX-License-Identifier: GPL-3.0-or-later
// A pad's on-screen keyboard, without SDL or drawing (panels/keyboard_view.hpp
// draws it): the keys stand as on the Steam Deck's, and are picked with the
// d-pad and A, or with a dot for each stick and the trigger on its side.
#pragma once

#include "input/gamepad_map.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <span>
#include <string>
#include <vector>

namespace d2d::client::pad {

enum class KeyKind { Letter, Space, Backspace, Enter, Shift, Caps, Hide, Arrow };
// A key's place in key widths, from the board's top left; `arrow` is an Arrow's.
struct BoardKey { KeyKind kind = KeyKind::Letter; char plain = 0, shifted = 0; int row = 0; float left = 0, width = 1; Key arrow = Key::Left; };
inline constexpr float kBoardWidth = 15.f;
inline constexpr int kBoardRows = 5;
[[nodiscard]] std::span<const BoardKey> board_keys();
// The key at `x` of `row`, both brought onto the board: its index.
[[nodiscard]] int key_at(int row, float x);

// What the field being typed in takes. The other keys are dim and type nothing.
enum class Takes { Any, Name, Address };
[[nodiscard]] bool taken(Takes takes, char letter);

// What a frame typed. `hide`: the cancel button or the Hide key.
struct Typed { std::string text; bool backspace = false, enter = false, hide = false; std::vector<Key> arrows; };

// Where a stick points on the board, in key widths and rows from its top left.
struct Dot { float x = 0, y = 0; };

class Keyboard {
public:
    // Opens for pad `pad`. What it holds now types nothing until it's let go. `capital`: the first letter is one.
    void open(int pad, Takes takes, bool capital);
    void close();
    // Closes, and the pad's cancel button goes on to the game for one frame.
    void close_with_cancel();
    [[nodiscard]] bool is_open() const { return open_; }
    [[nodiscard]] int pad() const { return pad_; }

    [[nodiscard]] Typed step(const Sample& sample, float seconds, const Config& config);
    // The pad's sample as the game may see it: all let go while it types, and after that until it is let go.
    [[nodiscard]] Sample for_game(int pad, const Sample& sample, const Config& config);
    // A closed keyboard's button to open it again was just pressed (Y).
    [[nodiscard]] bool reopens(const Sample& sample);

    // For the drawing. Two highlights while the sticks pick, else the d-pad's.
    [[nodiscard]] bool sticks() const { return sticks_; }
    [[nodiscard]] bool highlighted(int key) const { return sticks_ ? key == stick_[0].key || key == stick_[1].key : key == key_; }
    [[nodiscard]] int key() const { return key_; }
    [[nodiscard]] const Dot& dot(int side) const { return stick_[std::size_t(side)].dot; }
    [[nodiscard]] int stick_key(int side) const { return stick_[std::size_t(side)].key; }
    [[nodiscard]] bool shift() const { return shift_down_ || one_shot_; }
    [[nodiscard]] bool caps() const { return caps_; }
    // The character a Letter types now.
    [[nodiscard]] char letter(const BoardKey& key) const;
    [[nodiscard]] bool usable(const BoardKey& key) const;
    [[nodiscard]] Button confirm() const { return swapped_ ? Button::East : Button::South; }
    [[nodiscard]] Button cancel() const { return swapped_ ? Button::South : Button::East; }

private:
    struct Stick { int key = 0; bool armed = false; float tilt = 0, rested = 0; Dot dot; };
    void press(int key, Typed& typed);
    void move(int step_x, int step_y);
    // A stick's tilt puts its dot on the board; let go, it's back in the middle. Whether it points.
    bool point(int side, float x, float y, float seconds, float deadzone);

    bool open_ = false, sticks_ = false, caps_ = false, one_shot_ = false, shift_down_ = false, shift_spent_ = false, swapped_ = false;
    bool cancel_once_ = false;
    std::vector<int> letting_go_;                  // pads the game sees nothing of until they're let go
    int pad_ = -1, key_ = 0, last_side_ = 0;
    float column_ = 0;                             // where up and down go along, kept across a wide key
    Takes takes_ = Takes::Any;
    std::array<Stick, 2> stick_{};
    std::array<bool, std::size_t(Button::Count)> prev_{};
    bool reopen_held_ = true;
    std::array<float, 5> repeat_{};                // up, down, left, right, backspace: how long held
};

}  // namespace d2d::client::pad
