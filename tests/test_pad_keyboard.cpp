// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/pad_keyboard.cpp
// A pad's on-screen keyboard (apps/d2d/input/pad_keyboard.hpp): the d-pad and A, both sticks and their triggers, and
// what the game sees of the pad meanwhile.
#undef NDEBUG
#include "input/gamepad_map.hpp"
#include "input/pad_keyboard.hpp"

#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::client::pad;

namespace {

constexpr float kFrame = 1.f / 60.f;

struct Player {
    Keyboard keyboard;
    Config config;
    Sample sample;
    std::string text;
    int backspaces = 0, enters = 0, hides = 0;
    std::vector<Key> arrows;

    explicit Player(Takes takes = Takes::Any, bool capital = false) { keyboard.open(7, takes, capital); frame(); }
    void frame(int count = 1) {
        for (int index = 0; index < count; ++index) {
            const Typed typed = keyboard.step(sample, kFrame, config);
            text += typed.text;
            backspaces += typed.backspace;
            enters += typed.enter;
            hides += typed.hide;
            arrows.insert(arrows.end(), typed.arrows.begin(), typed.arrows.end());
        }
    }
    void hold(Button button, bool down = true) {
        if (button == Button::LeftTrigger) sample.left_trigger = down ? 1.f : 0.f;
        else if (button == Button::RightTrigger) sample.right_trigger = down ? 1.f : 0.f;
        else sample.held[std::size_t(button)] = down;
        frame();
    }
    void tap(Button button) { hold(button); hold(button, false); }
    [[nodiscard]] char at(int index) const { return keyboard.letter(board_keys()[std::size_t(index)]); }
    // The d-pad's way to `letter`: along the rows, then across.
    void go(char letter) {
        for (int row = 0; row < kBoardRows; ++row) {
            for (int step = 0; step < 15; ++step) {
                if (at(keyboard.key()) == letter) return;
                tap(Button::DpadRight);
            }
            tap(Button::DpadDown);
        }
        assert(false && "the d-pad never reached the key");
    }
};

void keys_fill_the_board() {
    std::vector<float> widths(kBoardRows, 0.f);
    for (const auto& key : board_keys()) {
        assert(key.left == widths[std::size_t(key.row)]);
        widths[std::size_t(key.row)] += key.width;
    }
    for (const float width : widths) assert(width == kBoardWidth);
    assert(board_keys()[std::size_t(key_at(9, 99.f))].arrow == Key::Right && key_at(-1, -1.f) == 0);
}

void dpad_and_a_type() {
    Player player{ Takes::Name, true };
    for (const char letter : std::string("Tyrael")) { player.go(letter); player.tap(Button::South); }
    assert(player.text == "Tyrael");                       // the first a capital, the rest not
    player.tap(Button::West);
    player.tap(Button::RightTrigger);                      // Enter while no stick points, as Steam's
    player.tap(Button::Start);
    player.tap(Button::East);
    assert(player.backspaces == 1 && player.enters == 2 && player.hides == 1);
    // Up and down come back to the column they left, past the wide space bar.
    player.go('n');
    const int from = player.keyboard.key();
    player.tap(Button::DpadDown);
    assert(board_keys()[std::size_t(player.keyboard.key())].kind == KeyKind::Space);
    player.tap(Button::DpadUp);
    assert(player.keyboard.key() == from);
}

void a_field_takes_its_own_letters() {
    Player name{ Takes::Name };
    name.tap(Button::North);
    name.go('1');
    name.tap(Button::South);
    name.go('-');
    name.tap(Button::South);
    assert(name.text == "-");
    Player address{ Takes::Address };
    for (const char letter : std::string("10.0.0.7")) { address.go(letter); address.tap(Button::South); }
    assert(address.text == "10.0.0.7");
    Player chat;
    chat.tap(Button::North);
    assert(chat.text == " ");
}

void shift_and_caps() {
    Player player;
    player.go('a');
    player.tap(Button::LeftShoulder);                      // a tap: the next letter alone
    player.tap(Button::South);
    player.tap(Button::South);
    player.hold(Button::LeftTrigger);                      // held: every letter
    player.tap(Button::South);
    player.tap(Button::South);
    player.hold(Button::LeftTrigger, false);
    player.tap(Button::South);
    player.tap(Button::LeftStick);                         // caps, which Shift turns round
    player.tap(Button::South);
    player.tap(Button::LeftShoulder);
    player.tap(Button::South);
    assert(player.text == "AaAAaAa");
}

void sticks_and_triggers_type() {
    Player player;
    const auto left_key = [&] { return player.at(player.keyboard.stick_key(0)); };
    const char home = left_key(), right = player.at(player.keyboard.stick_key(1));
    const float middle_x = player.keyboard.dot(0).x, middle_y = player.keyboard.dot(0).y;
    // A resting stick's drift points at nothing; just past it the dot has hardly moved.
    player.sample.lx = player.config.deadzone - .01f;
    player.frame(20);
    assert(home == 'd' && !player.keyboard.sticks());
    player.sample.lx = player.config.deadzone + .05f;
    player.frame();
    assert(player.keyboard.sticks() && left_key() == home && player.keyboard.dot(0).x - middle_x < .3f);
    // The dot is where the stick is in the same frame, held or not: it doesn't travel.
    player.sample.lx = -.5f;
    player.frame();
    const float there = player.keyboard.dot(0).x;
    assert(left_key() == 'a');
    player.frame(60);
    assert(player.keyboard.dot(0).x == there && left_key() == 'a');
    player.tap(Button::LeftTrigger);
    player.tap(Button::RightTrigger);
    assert(player.text == std::string("a") + right && player.enters == 0 && !player.keyboard.shift());
    // Let go: a trigger that comes a moment late still types it, then the dot's in the middle again.
    player.sample.lx = -.3f;
    player.frame();
    player.sample.lx = 0.f;
    player.frame(3);
    player.tap(Button::LeftTrigger);
    assert(player.text.back() == 'a');
    player.frame(6);
    assert(left_key() == home && player.keyboard.dot(0).x == middle_x && player.keyboard.dot(0).y == middle_y);
    player.tap(Button::Start);
    assert(player.enters == 1);
    // The d-pad takes over from the last key a stick had, and the triggers are Shift and Enter again.
    player.tap(Button::DpadLeft);
    assert(!player.keyboard.sticks());
    player.tap(Button::RightTrigger);
    assert(player.enters == 2);
}

// Both sticks' circles have every key between them.
void every_key_is_in_reach() {
    std::vector<bool> reached(board_keys().size(), false);
    for (int side = 0; side < 2; ++side)
        for (int turn = 0; turn < 90; ++turn)
            for (int out = 0; out <= 20; ++out) {
                Player player;
                const float angle = float(turn) * 0.0698132f, tilt = float(out) / 20.f;
                (side == 0 ? player.sample.lx : player.sample.rx) = std::cos(angle) * tilt;
                (side == 0 ? player.sample.ly : player.sample.ry) = std::sin(angle) * tilt;
                player.frame();
                reached[std::size_t(player.keyboard.stick_key(side))] = true;
            }
    for (const bool found : reached) assert(found);
}

// A thumb that shakes on the edge between two keys keeps the one it had.
void a_shaking_thumb_keeps_its_key() {
    Player player;
    int key = player.keyboard.stick_key(0);
    bool changed = false;
    for (float tilt = player.config.deadzone; tilt < 1.f; tilt += .01f) {      // out until the key changes
        player.sample.lx = tilt;
        player.frame();
        const int was = std::exchange(key, player.keyboard.stick_key(0));
        changed = was != key;
        if (changed) break;
    }
    assert(changed);
    const float edge = player.sample.lx;
    for (int shake = 0; shake < 40; ++shake) {
        player.sample.lx = edge + (shake % 2 == 0 ? .015f : -.015f);
        player.frame();
        assert(player.keyboard.stick_key(0) == key);
    }
}

void a_held_button_repeats() {
    Player player;
    player.hold(Button::West);
    player.frame(60);                                      // a second: the press, then one each 0.12 s after 0.35 s
    assert(player.backspaces >= 6 && player.backspaces <= 8);
    player.hold(Button::West, false);
    const int before = player.backspaces;
    player.frame(60);
    assert(player.backspaces == before);
}

void what_was_held_types_nothing() {
    Player player;
    player.sample.held[std::size_t(Button::South)] = player.sample.held[std::size_t(Button::West)] = true;
    player.sample.lx = 1.f;
    player.keyboard.open(7, Takes::Any, false);
    player.frame(60);
    assert(player.text.empty() && player.backspaces == 0 && !player.keyboard.sticks());
}

void the_game_sees_nothing_till_let_go() {
    Player player;
    Sample sample;
    sample.held[std::size_t(Button::East)] = true;
    sample.lx = 1.f;
    const auto expect_east = [&](int pad, [[maybe_unused]] bool want) {
        const bool east = player.keyboard.for_game(pad, sample, player.config).held[std::size_t(Button::East)];
        assert(east == want);
    };
    expect_east(7, false);
    expect_east(3, true);                                  // another pad plays on
    player.keyboard.close();
    expect_east(7, false);
    expect_east(7, false);
    sample = {};
    expect_east(7, false);
    sample.held[std::size_t(Button::East)] = true;
    expect_east(7, true);
    // Closed with the cancel button: the game gets that press once.
    player.keyboard.open(7, Takes::Name, false);
    player.keyboard.close_with_cancel();
    expect_east(7, true);
    expect_east(7, false);
    sample = {};
    expect_east(7, false);
    // Y opens it again on a new press only.
    const auto expect_reopens = [&]([[maybe_unused]] bool want) {
        const bool reopens = player.keyboard.reopens(sample);
        assert(reopens == want);
    };
    sample.held[std::size_t(Button::North)] = true;
    expect_reopens(false);
    sample = {};
    expect_reopens(false);
    sample.held[std::size_t(Button::North)] = true;
    expect_reopens(true);
    expect_reopens(false);
    // Another pad takes the keyboard: the first one's held button is still not the game's till it's let go.
    sample.held[std::size_t(Button::East)] = true;
    player.keyboard.open(7, Takes::Name, false);
    player.keyboard.close();
    player.keyboard.open(3, Takes::Name, false);
    expect_east(7, false);
    expect_east(3, false);
    player.keyboard.close();
    expect_east(7, false);
    sample = {};
    expect_east(7, false);
    sample.held[std::size_t(Button::East)] = true;
    expect_east(7, true);
    expect_east(3, false);
}

}  // namespace

int main() try {
    keys_fill_the_board();
    dpad_and_a_type();
    a_field_takes_its_own_letters();
    shift_and_caps();
    sticks_and_triggers_type();
    every_key_is_in_reach();
    a_shaking_thumb_keeps_its_key();
    a_held_button_repeats();
    what_was_held_types_nothing();
    the_game_sees_nothing_till_let_go();
    std::puts("OK: the pad's keyboard");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pad_keyboard: %s\n", error.what());
    return 1;
}
