// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for input/pad_keyboard.hpp. The keys' places, X, Y, the left
// stick's click, and the triggers' two jobs (Shift and Enter, or picking while
// the sticks point) are the Steam client's own US keyboard's as of November
// 2026. LB and Start are ours: Shift and Enter while the triggers pick.
#include "input/pad_keyboard.hpp"

#include "input/gamepad_map.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <span>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client::pad {

namespace {

constexpr float kCurve = 1.25f;                    // finer near the middle than at the edge
constexpr float kReach = 1.1f;                     // the outer keys before the stick's very edge
constexpr float kKeepsKey = 0.2f;                  // how far past its key's edge a dot keeps it, in keys: a shaking thumb
constexpr float kSpringBack = 6.f;                 // tilt lost a second beyond which the stick is springing back, not steered
constexpr float kLate = 0.1f;                      // a stick let go: its key stays this long, for a trigger pressed late
constexpr float kDotReturns = 30.f;                // how fast the dot is back in the middle: its share of the way, a second

struct Half { float left = 0, right = 0; };
constexpr std::array<Half, 2> kHalves{ { { 0.f, 8.f }, { 6.f, kBoardWidth } } };   // the middle keys are on both

std::vector<BoardKey> build_keys() {
    std::vector<BoardKey> keys;
    int row = 0;
    float left = 0;
    const auto add = [&](BoardKey key) {
        key.row = row;
        key.left = left;
        left += key.width;
        keys.push_back(key);
    };
    const auto letters = [&](std::string_view plain, std::string_view shifted) {
        for (std::size_t index = 0; index < plain.size(); ++index) add({ .plain = plain[index], .shifted = shifted[index] });
    };
    const auto next_row = [&] { ++row; left = 0; };
    letters("`1234567890-=", "~!@#$%^&*()_+");
    add({ .kind = KeyKind::Backspace, .width = 2.f });
    next_row();
    add({ .plain = '_', .shifted = '_', .width = 1.5f });          // Steam's Tab, of no use here; a name may have one
    letters("qwertyuiop[]", "QWERTYUIOP{}");
    add({ .plain = '\\', .shifted = '|', .width = 1.5f });
    next_row();
    add({ .kind = KeyKind::Caps, .width = 1.75f });
    letters("asdfghjkl;'", "ASDFGHJKL:\"");
    add({ .kind = KeyKind::Enter, .width = 2.25f });
    next_row();
    add({ .kind = KeyKind::Shift, .width = 2.25f });
    letters("zxcvbnm,./", "ZXCVBNM<>?");
    add({ .kind = KeyKind::Shift, .width = 2.75f });
    next_row();
    add({ .kind = KeyKind::Hide, .width = 2.25f });
    add({ .kind = KeyKind::Space, .plain = ' ', .shifted = ' ', .width = 8.75f });
    for (const Key arrow : { Key::Left, Key::Up, Key::Down, Key::Right }) add({ .kind = KeyKind::Arrow, .arrow = arrow });
    return keys;
}

bool is_letter(char letter) { return (letter >= 'a' && letter <= 'z') || (letter >= 'A' && letter <= 'Z'); }

float middle(const BoardKey& key) { return key.left + key.width / 2; }

Dot home(int side) {
    const auto& half = kHalves[std::size_t(side)];
    return { (half.left + half.right) / 2, float(kBoardRows) / 2 };
}

int key_under(const Dot& dot) { return key_at(int(dot.y), dot.x); }

}  // namespace

std::span<const BoardKey> board_keys() {
    static const std::vector<BoardKey> keys = build_keys();
    return keys;
}

int key_at(int row, float x) {
    const auto keys = board_keys();
    row = std::clamp(row, 0, kBoardRows - 1);
    int found = 0;
    for (std::size_t index = 0; index < keys.size(); ++index)
        if (keys[index].row == row && (keys[index].left <= x || keys[index].left == 0.f)) found = int(index);
    return found;
}

bool taken(Takes takes, char letter) {
    switch (takes) {
        case Takes::Name: return is_letter(letter) || letter == '-' || letter == '_';
        case Takes::Address: return is_letter(letter) || (letter >= '0' && letter <= '9') || letter == '.' || letter == ':' || letter == '-';
        case Takes::Any: break;
    }
    return true;
}

void Keyboard::open(int pad, Takes takes, bool capital) {
    auto letting_go = std::move(letting_go_);      // another pad's is still its own
    *this = {};
    letting_go_ = std::move(letting_go);
    open_ = true;
    pad_ = pad;
    takes_ = takes;
    one_shot_ = capital;
    prev_.fill(true);
    repeat_.fill(-1.f);
    column_ = kBoardWidth / 2;
    key_ = key_at(takes == Takes::Address ? 0 : kBoardRows / 2, column_);
    column_ = middle(board_keys()[std::size_t(key_)]);
    for (int side = 0; side < 2; ++side) {
        auto& stick = stick_[std::size_t(side)];
        stick.dot = home(side);
        stick.key = key_under(stick.dot);
    }
}

void Keyboard::close() {
    if (!open_) return;
    open_ = false;
    reopen_held_ = true;
    if (!std::ranges::contains(letting_go_, pad_)) letting_go_.push_back(pad_);
}

void Keyboard::close_with_cancel() {
    if (!open_) return;
    close();
    cancel_once_ = true;
}

char Keyboard::letter(const BoardKey& key) const {
    const bool upper = is_letter(key.plain) ? shift() != caps_ : shift();
    return upper ? key.shifted : key.plain;
}

bool Keyboard::usable(const BoardKey& key) const {
    return (key.kind != KeyKind::Letter && key.kind != KeyKind::Space) || taken(takes_, letter(key));
}

void Keyboard::press(int index, Typed& typed) {
    const auto& key = board_keys()[std::size_t(index)];
    switch (key.kind) {
        case KeyKind::Letter: case KeyKind::Space:
            if (!usable(key)) return;
            typed.text += letter(key);
            one_shot_ = false;
            shift_spent_ = true;
            break;
        case KeyKind::Backspace: typed.backspace = true; break;
        case KeyKind::Enter: typed.enter = true; break;
        case KeyKind::Shift: one_shot_ = !one_shot_; break;
        case KeyKind::Caps: caps_ = !caps_; break;
        case KeyKind::Hide: typed.hide = true; break;
        case KeyKind::Arrow: typed.arrows.push_back(key.arrow); break;
    }
}

void Keyboard::move(int step_x, int step_y) {
    const auto keys = board_keys();
    if (step_y != 0) key_ = key_at((keys[std::size_t(key_)].row + step_y + kBoardRows) % kBoardRows, column_);
    if (step_x == 0) return;
    const int row = keys[std::size_t(key_)].row, first = key_at(row, 0.f), last = key_at(row, kBoardWidth);
    key_ += step_x;
    if (key_ < first) key_ = last;
    else if (key_ > last) key_ = first;
    column_ = middle(keys[std::size_t(key_)]);
}

bool Keyboard::point(int side, float x, float y, float seconds, float deadzone) {
    auto& stick = stick_[std::size_t(side)];
    const float tilt = std::min(std::hypot(x, y), 1.f), was = std::exchange(stick.tilt, tilt), start = std::clamp(deadzone, 0.f, 0.9f);
    const Dot middle_of = home(side);
    if (tilt <= start) {
        stick.armed = true;                        // one held out as the keyboard opened points from here on
        const float share = std::min(kDotReturns * seconds, 1.f);
        stick.dot = { std::lerp(stick.dot.x, middle_of.x, share), std::lerp(stick.dot.y, middle_of.y, share) };
        stick.rested += seconds;
        if (stick.rested >= kLate) { stick.dot = middle_of; stick.key = key_under(middle_of); }
        return false;
    }
    if (!stick.armed) return false;
    stick.rested = 0.f;
    // From nothing at the dead zone's edge, and the stick's circle out to a square, so the corners' keys are in reach.
    const float outward = std::pow((tilt - start) / (1.f - start), kCurve) * kReach / std::max(std::abs(x), std::abs(y));
    const auto& half = kHalves[std::size_t(side)];
    stick.dot = { middle_of.x + std::clamp(x * outward, -1.f, 1.f) * (half.right - half.left) / 2,
                  middle_of.y + std::clamp(y * outward, -1.f, 1.f) * float(kBoardRows) / 2 };
    if (was - tilt > kSpringBack * seconds) return true;
    const auto& held = board_keys()[std::size_t(stick.key)];
    const bool keeps = stick.dot.x > held.left - kKeepsKey && stick.dot.x < held.left + held.width + kKeepsKey
                    && stick.dot.y > float(held.row) - kKeepsKey && stick.dot.y < float(held.row + 1) + kKeepsKey;
    if (!keeps) stick.key = key_under(stick.dot);
    return true;
}

Typed Keyboard::step(const Sample& sample, float seconds, const Config& config) {
    Typed typed;
    if (!open_) return typed;
    auto held = sample.held;
    const auto trigger = [&](Button which, float value) {
        held[std::size_t(which)] = value >= (prev_[std::size_t(which)] ? config.trigger_release : config.trigger_press);
    };
    trigger(Button::LeftTrigger, sample.left_trigger);
    trigger(Button::RightTrigger, sample.right_trigger);
    const auto down = [&](Button which) { return held[std::size_t(which)]; };
    const auto pressed = [&](Button which) { return held[std::size_t(which)] && !prev_[std::size_t(which)]; };
    // A press, then more of them while it's held.
    const auto repeats = [&](std::size_t slot, Button which) {
        float& time = repeat_[slot];
        if (pressed(which)) { time = 0.f; return true; }
        if (!down(which) || time < 0.f) { time = -1.f; return false; }
        const auto count = [](float held_for) { return held_for < kDpadRepeatDelay ? 0 : 1 + int((held_for - kDpadRepeatDelay) / kDpadRepeatEvery); };
        const int before = count(time);
        time += seconds;
        return count(time) > before;
    };

    const std::array<std::pair<float, float>, 2> tilts{ { { sample.lx, sample.ly }, { sample.rx, sample.ry } } };
    for (int side = 0; side < 2; ++side)
        if (point(side, tilts[std::size_t(side)].first, tilts[std::size_t(side)].second, seconds, config.deadzone)) {
            sticks_ = true;
            last_side_ = side;
        }

    const int step_y = int(repeats(1, Button::DpadDown)) - int(repeats(0, Button::DpadUp));
    const int step_x = int(repeats(3, Button::DpadRight)) - int(repeats(2, Button::DpadLeft));
    if (step_x != 0 || step_y != 0) {
        if (std::exchange(sticks_, false)) {           // the d-pad goes on from the stick's key
            key_ = stick_[std::size_t(last_side_)].key;
            column_ = middle(board_keys()[std::size_t(key_)]);
        }
        move(step_x, step_y);
    }

    // Shift while held, and a tap for the next letter alone.
    const bool shift_was = std::exchange(shift_down_, (down(Button::LeftShoulder) && (shift_down_ || pressed(Button::LeftShoulder)))
                                                   || (!sticks_ && down(Button::LeftTrigger) && (shift_down_ || pressed(Button::LeftTrigger))));
    if (shift_down_ && !shift_was) shift_spent_ = std::exchange(one_shot_, false);
    if (!shift_down_ && shift_was && !shift_spent_) one_shot_ = true;
    if (pressed(Button::LeftStick)) caps_ = !caps_;

    swapped_ = config.swap_confirm;
    if (pressed(confirm())) press(sticks_ ? stick_[std::size_t(last_side_)].key : key_, typed);
    if (sticks_) {
        if (pressed(Button::LeftTrigger)) { last_side_ = 0; press(stick_[0].key, typed); }
        if (pressed(Button::RightTrigger)) { last_side_ = 1; press(stick_[1].key, typed); }
    } else if (pressed(Button::RightTrigger)) typed.enter = true;
    if (pressed(Button::North) && taken(takes_, ' ')) typed.text += ' ';
    if (repeats(4, Button::West)) typed.backspace = true;
    if (pressed(Button::Start)) typed.enter = true;
    if (pressed(cancel())) typed.hide = true;
    prev_ = held;
    return typed;
}

bool Keyboard::reopens(const Sample& sample) {
    const bool held = sample.held[std::size_t(Button::North)];
    return !std::exchange(reopen_held_, held) && held;
}

Sample Keyboard::for_game(int pad, const Sample& sample, const Config& config) {
    if (open_ && pad == pad_) return {};
    if (!std::ranges::contains(letting_go_, pad)) return sample;
    if (pad == pad_ && std::exchange(cancel_once_, false)) {
        Sample cancel;
        cancel.held[std::size_t(config.swap_confirm ? Button::South : Button::East)] = true;
        return cancel;
    }
    const bool let_go = std::ranges::none_of(sample.held, [](bool held) { return held; })
                     && std::hypot(sample.lx, sample.ly) <= config.deadzone && std::hypot(sample.rx, sample.ry) <= config.deadzone
                     && sample.left_trigger < config.trigger_release && sample.right_trigger < config.trigger_release;
    if (let_go) std::erase(letting_go_, pad);
    return {};
}

}  // namespace d2d::client::pad
