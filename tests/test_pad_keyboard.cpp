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
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <string>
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
    const auto right_key = [&] { return player.at(player.keyboard.stick_key(1)); };
    const char home = left_key(), right = right_key();
    // A slight tilt, or one that wavers short of a push, moves nothing.
    for (const float tilt : { .2f, .45f, .3f, .48f }) { player.sample.lx = tilt; player.frame(20); assert(left_key() == home); }
    assert(!player.keyboard.sticks());
    // One push, one key; still out past the wait, more of them; let go, it stays there.
    player.sample.lx = -.8f;
    player.frame(5);
    assert(player.keyboard.sticks() && home == 'd' && left_key() == 's');
    player.sample.lx = -.55f; player.sample.ly = .5f;      // a wavering hand: still the same push
    player.frame(5);
    assert(left_key() == 's');
    player.sample.lx = player.sample.ly = 0.f;
    player.frame(60);
    assert(left_key() == 's' && right_key() == right);
    player.sample.ly = -1.f;
    player.frame();
    player.sample.ly = 0.f;
    player.frame();
    assert(left_key() == 'w');
    player.tap(Button::LeftTrigger);
    player.tap(Button::RightTrigger);
    assert(player.text == std::string("w") + right && player.enters == 0 && !player.keyboard.shift());
    player.tap(Button::Start);
    assert(player.enters == 1);
    // The d-pad takes over from the last key a stick had, and the triggers are Shift and Enter again.
    player.tap(Button::DpadLeft);
    assert(!player.keyboard.sticks());
    player.tap(Button::RightTrigger);
    assert(player.enters == 2);
}

// The two sticks' pushes reach every key between them.
void every_key_is_in_reach() {
    std::vector<bool> reached(board_keys().size(), false);
    for (int side = 0; side < 2; ++side)
        for (int down = -3; down <= 3; ++down)
            for (int across = -8; across <= 8; ++across) {
                Player player;
                const auto push = [&](float x, float y, int times) {
                    for (int index = 0; index < times; ++index) {
                        (side == 0 ? player.sample.lx : player.sample.rx) = x;
                        (side == 0 ? player.sample.ly : player.sample.ry) = y;
                        player.frame();
                        player.sample = {};
                        player.frame();
                    }
                };
                push(0.f, down < 0 ? -1.f : 1.f, std::abs(down));
                push(across < 0 ? -1.f : 1.f, 0.f, std::abs(across));
                reached[std::size_t(player.keyboard.stick_key(side))] = true;
            }
    for (const bool found : reached) assert(found);
}

// Held out, it goes along by itself, faster further out, and stops when it's let go.
void a_held_stick_goes_on() {
    const auto keys_in = [](float tilt) {
        Player player;
        const int from = player.keyboard.stick_key(1);
        player.sample.rx = tilt;
        player.frame(30);                                  // 0.5 s: the push, then 0.15 s of more
        return player.keyboard.stick_key(1) - from;
    };
    assert(keys_in(.55f) == 2 && keys_in(1.f) > 2);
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
    const auto east = [&](int pad) { return player.keyboard.for_game(pad, sample, player.config).held[std::size_t(Button::East)]; };
    assert(!east(7) && east(3));                           // another pad plays on
    player.keyboard.close();
    assert(!east(7) && !east(7));
    sample = {};
    assert(!east(7));
    sample.held[std::size_t(Button::East)] = true;
    assert(east(7));
    // Closed with the cancel button: the game gets that press once.
    player.keyboard.open(7, Takes::Name, false);
    player.keyboard.close_with_cancel();
    assert(east(7) && !east(7));
    sample = {};
    assert(!east(7));
    // Y opens it again on a new press only.
    sample.held[std::size_t(Button::North)] = true;
    assert(!player.keyboard.reopens(sample));
    sample = {};
    assert(!player.keyboard.reopens(sample));
    sample.held[std::size_t(Button::North)] = true;
    assert(player.keyboard.reopens(sample) && !player.keyboard.reopens(sample));
}

}  // namespace

int main() try {
    keys_fill_the_board();
    dpad_and_a_type();
    a_field_takes_its_own_letters();
    shift_and_caps();
    sticks_and_triggers_type();
    every_key_is_in_reach();
    a_held_stick_goes_on();
    a_held_button_repeats();
    what_was_held_types_nothing();
    the_game_sees_nothing_till_let_go();
    std::puts("OK: the pad's keyboard");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pad_keyboard: %s\n", error.what());
    return 1;
}
