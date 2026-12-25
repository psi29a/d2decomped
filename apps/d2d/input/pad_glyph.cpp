// SPDX-License-Identifier: GPL-3.0-or-later
// d2d's own icons (game.exe has no pad), drawn in code: no image files, and
// the PlayStation shapes the game's fonts lack.
#include "input/pad_glyph.hpp"

#include "common.hpp"
#include "input/gamepad_map.hpp"
#include "render/canvas.hpp"
#include "render/draw_list.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <initializer_list>
#include <numbers>
#include <string>
#include <string_view>

namespace d2d::client::pad {

namespace {

[[nodiscard]] std::string_view hold_word(const PromptLook& look) { return look.twice ? "Twice " : ""; }   // the ring says hold
constexpr char kMark = '\x01', kHoldMark = '\x02', kTiltMark = '\x03';   // then '0' + the button
constexpr int kRingRoom = 4;                     // either side of a hold's icon
constexpr std::array<std::uint8_t, 3> kFill{ 18, 16, 13 }, kInk{ 240, 236, 224 };
constexpr float kPi = std::numbers::pi_v<float>;

void blend(Sketch& sketch, int x, int y, const std::array<std::uint8_t, 3>& colour, float cover) {
    sketch.cover(x, y, { colour[0], colour[1], colour[2], 0xFF }, cover);
}

// The distance from (x, y) to a rounded box's edge, below 0 inside; x and y from its centre.
float box_edge(float x, float y, float half_width, float half_height, float radius) {
    const float dx = std::abs(x) - half_width + radius, dy = std::abs(y) - half_height + radius;
    return std::hypot(std::max(dx, 0.f), std::max(dy, 0.f)) + std::min(std::max(dx, dy), 0.f) - radius;
}

float line_edge(float x, float y, float from_x, float from_y, float to_x, float to_y) {
    const float along_x = to_x - from_x, along_y = to_y - from_y;
    const float length = along_x * along_x + along_y * along_y;
    const float share = length > 0 ? std::clamp(((x - from_x) * along_x + (y - from_y) * along_y) / length, 0.f, 1.f) : 0.f;
    return std::hypot(x - from_x - along_x * share, y - from_y - along_y * share);
}

// The next icon of `prompt` at or after `from`: its mark's place, or npos.
std::size_t next_mark(std::string_view prompt, std::size_t from) {
    constexpr std::string_view kMarks{ "\x01\x02\x03" };
    for (std::size_t at = prompt.find_first_of(kMarks, from); at != std::string_view::npos; at = prompt.find_first_of(kMarks, at + 1))
        if (at + 1 < prompt.size() && prompt[at + 1] >= '0' && prompt[at + 1] < '0' + int(Button::Count)) return at;
    return std::string_view::npos;
}

// Walks a prompt's runs of text and its icons in order.
template <class Text, class Icon>
void walk_prompt(std::string_view prompt, const Text& text, const Icon& icon) {
    for (std::size_t at = 0; at < prompt.size();) {
        const std::size_t mark = next_mark(prompt, at);
        if (mark != at) text(prompt.substr(at, mark == std::string_view::npos ? mark : mark - at));
        if (mark == std::string_view::npos) return;
        icon(Button(prompt[mark + 1] - '0'), prompt[mark] == kHoldMark, prompt[mark] == kTiltMark);
        at = mark + 2;
    }
}

}  // namespace

ButtonShape button_shape(Family family, Button button) {
    using Outline = ButtonShape::Outline;
    ButtonShape shape;
    shape.text = label(family, button);
    const auto lines = [&](std::initializer_list<GlyphLine> strokes) { shape.text = {}; shape.lines = strokes; };
    constexpr std::array<std::uint8_t, 3> kGreen{ 122, 196, 88 }, kRed{ 224, 92, 80 }, kBlue{ 104, 156, 232 }, kYellow{ 236, 196, 72 }, kPink{ 222, 132, 188 };
    switch (button) {
        case Button::South: case Button::East: case Button::West: case Button::North:
            if (family == Family::Xbox) shape.tint = button == Button::South ? kGreen : button == Button::East ? kRed : button == Button::West ? kBlue : kYellow;
            if (family == Family::PlayStation) {
                shape.tint = button == Button::South ? kBlue : button == Button::East ? kRed : button == Button::West ? kPink : kGreen;
                if (button == Button::South) lines({ { .32f, .32f, .68f, .68f }, { .68f, .32f, .32f, .68f } });
                else if (button == Button::West) lines({ { .33f, .33f, .67f, .33f }, { .67f, .33f, .67f, .67f }, { .67f, .67f, .33f, .67f }, { .33f, .67f, .33f, .33f } });
                else if (button == Button::North) lines({ { .5f, .28f, .71f, .64f }, { .71f, .64f, .29f, .64f }, { .29f, .64f, .5f, .28f } });
                else {
                    shape.text = {};
                    for (int step = 0; step < 12; ++step) {
                        const float turn = 2.f * kPi / 12.f, angle = float(step) * turn;
                        shape.lines.push_back({ .5f + .2f * std::cos(angle), .5f + .2f * std::sin(angle),
                                                .5f + .2f * std::cos(angle + turn), .5f + .2f * std::sin(angle + turn) });
                    }
                }
            }
            break;
        case Button::Back:
            if (family == Family::PlayStation) lines({ { .5f, .3f, .5f, .7f }, { .34f, .36f, .4f, .64f }, { .66f, .36f, .6f, .64f } });
            else if (family == Family::Nintendo) lines({ { .3f, .5f, .7f, .5f } });
            else lines({ { .28f, .3f, .56f, .3f }, { .56f, .3f, .56f, .56f }, { .56f, .56f, .28f, .56f }, { .28f, .56f, .28f, .3f },
                         { .68f, .44f, .72f, .44f }, { .72f, .44f, .72f, .7f }, { .72f, .7f, .44f, .7f }, { .44f, .7f, .44f, .66f } });
            break;
        case Button::Start:
            if (family == Family::Nintendo) lines({ { .3f, .5f, .7f, .5f }, { .5f, .3f, .5f, .7f } });
            else lines({ { .3f, .36f, .7f, .36f }, { .3f, .5f, .7f, .5f }, { .3f, .64f, .7f, .64f } });
            break;
        case Button::LeftShoulder: case Button::RightShoulder: shape.outline = Outline::Shoulder; break;
        case Button::LeftTrigger: case Button::RightTrigger: shape.outline = Outline::Trigger; break;
        case Button::LeftStick: case Button::RightStick: shape.outline = Outline::Stick; break;
        case Button::DpadUp: shape.outline = Outline::Cross; lines({ { .5f, .16f, .5f, .36f } }); break;
        case Button::DpadDown: shape.outline = Outline::Cross; lines({ { .5f, .64f, .5f, .84f } }); break;
        case Button::DpadLeft: shape.outline = Outline::Cross; lines({ { .16f, .5f, .36f, .5f } }); break;
        case Button::DpadRight: shape.outline = Outline::Cross; lines({ { .64f, .5f, .84f, .5f } }); break;
        case Button::Count: shape.text = "-"; break;
    }
    return shape;
}

std::string glyph(Button button) {
    if (button >= Button::Count) return "-";
    return { kMark, char('0' + int(button)) };
}

std::string tilt_glyph(Button stick) {
    if (stick >= Button::Count) return "-";
    return { kTiltMark, char('0' + int(stick)) };
}

std::string hold_glyph(Button button) {
    if (button >= Button::Count) return "-";
    return { kHoldMark, char('0' + int(button)) };
}

Button button_of(const Bindings& bindings, Action action) {
    const auto& pair = bindings[action];
    return pair[0] != Bindings::kNone ? pair[0] : pair[1];
}

std::string plain(Family family, std::string_view prompt) {
    std::string out;
    walk_prompt(prompt, [&](std::string_view text) { out += text; }, [&](Button button, bool hold, bool /*tilt*/) { out += (hold ? "Hold " : "") + std::string(label(family, button)); });
    return out;
}

namespace {

// Beside a stick's cap: the click's arrow on its right, or half as much on either side for the tilt's two.
int stick_room(const PromptLook& look, const ButtonShape& shape) { return shape.outline == ButtonShape::Outline::Stick ? look.size * 5 / 8 : 0; }

int cap_width(const PromptLook& look, const ButtonShape& shape) {
    if (shape.text.empty()) return look.size;
    const int text = look.font ? look.font->measure(shape.text) : 0;
    return std::max(look.size + (shape.outline == ButtonShape::Outline::Round ? 0 : 2), text + (shape.text.size() > 1 ? 9 : 0));
}

// An arrow's cover at (x, y) from its middle, pointing down, `tall` high; `foot`: onto a line.
float arrow_cover(float x, float y, float tall, bool foot) {
    const float half = tall / 2;
    const float head = (half - (foot ? tall * .22f : 0.f)) - y;        // rows up from the point
    const float triangle = std::min(head * .9f - std::abs(x), tall * .45f - head) + .5f;
    const float stem = std::min(tall * .1f + .3f - std::abs(x), std::min(y + half, head)) + .5f;
    const float line = foot ? std::min(tall * .42f - std::abs(x), tall * .07f + .2f - std::abs(y - half)) + .5f : 0.f;
    return std::clamp(std::max({ triangle, foot ? stem : 0.f, line }), 0.f, 1.f);
}

// The icon without its letters, its box's corner at (0, 0).
Stamp icon_art(const ButtonShape& shape, int size, int width, int room, bool lit, float ring, bool tilt) {
    using Outline = ButtonShape::Outline;
    constexpr int kAround = 4;                       // the ring's
    Sketch sketch(-kAround, -kAround, width + room + 2 * kAround, size + 2 * kAround);
    int left = 0;
    constexpr int top = 0;
    if (room > 0) {
        const float middle = float(top) + float(size) / 2, tall = float(size) * (tilt ? .5f : .8f);
        for (int y = top; y < top + size; ++y)
            for (int x = left; x < left + width + room; ++x) {
                const float at_x = float(x) + .5f, at_y = float(y) + .5f - middle;
                const float from_left = at_x - float(left), from_right = float(left + width + room) - at_x;
                const float cover = tilt ? std::max(arrow_cover(at_y, float(room) / 4 - from_left, tall, false), arrow_cover(at_y, float(room) / 4 - from_right, tall, false))
                                         : arrow_cover(float(room) / 2 - .5f - from_right, at_y, tall, true);
                blend(sketch, x, y, shape.tint, cover);
            }
        if (tilt) left += room / 2;
    }
    const float half_width = float(width) / 2, half_height = float(size) / 2;
    const float centre_x = float(left) + half_width, centre_y = float(top) + half_height;
    const float stroke = std::max(1.f, float(size) / 14.f);
    const auto edge_at = [&](float x, float y) {
        switch (shape.outline) {
            case Outline::Shoulder: return box_edge(x, y, half_width, half_height * .78f, half_height * .32f);
            case Outline::Trigger: return y < 0 ? box_edge(x, y, half_width, half_height, half_height * .75f) : box_edge(x, y, half_width, half_height, half_height * .2f);
            case Outline::Cross: return std::min(box_edge(x, y, half_width, half_height * .38f, 1.f), box_edge(x, y, half_width * .38f, half_height, 1.f));
            default: return box_edge(x, y, half_width, half_height, half_height);
        }
    };
    const auto& face = lit ? shape.tint : kFill;
    const auto& ink = lit ? kFill : kInk;
    for (int y = top - 4; y < top + size + 4; ++y)
        for (int x = left - 4; x < left + width + 4; ++x) {
            const float dx = float(x) + .5f - centre_x, dy = float(y) + .5f - centre_y;
            const float edge = edge_at(dx, dy);
            blend(sketch, x, y, face, (.5f - edge) * .92f);
            blend(sketch, x, y, shape.tint, (.5f + stroke / 2 - std::abs(edge + stroke / 2)) * (shape.outline == Outline::Cross ? .7f : 1.f));
            for (const auto& line : shape.lines) {
                const float reach = line_edge(dx, dy, (line.from_x - .5f) * float(width), (line.from_y - .5f) * float(size),
                                              (line.to_x - .5f) * float(width), (line.to_y - .5f) * float(size));
                const bool arm = shape.outline == Outline::Cross;   // the d-pad's pressed arm, filled
                blend(sketch, x, y, ink, .5f + (arm ? float(size) / 7.f : stroke * .65f) - reach);
            }
            if (ring >= 0.f) {
                const float around = .5f + 1.f - std::abs(box_edge(dx, dy, half_width + 2.5f, half_height + 2.5f, half_height + 2.5f));
                const float turn = std::fmod(std::atan2(dx, -dy) + 2.f * kPi, 2.f * kPi) / (2.f * kPi);
                blend(sketch, x, y, turn <= ring ? kInk : std::array<std::uint8_t, 3>{ 70, 62, 48 }, around);
            }
        }
    return sketch.stamp();
}

}  // namespace

int button_width(const PromptLook& look, Button button, bool /*tilt*/) {
    const auto shape = button_shape(look.family, button);
    return cap_width(look, shape) + stick_room(look, shape);
}

void draw_button(const Canvas& canvas, const PromptLook& look, Button button, int left, int top, bool lit, float ring, bool tilt) {
    if (button >= Button::Count || look.size <= 0) return;
    const auto shape = button_shape(look.family, button);
    const int width = cap_width(look, shape), room = stick_room(look, shape);
    constexpr float kRingSteps = 64.f;
    const int step = ring < 0.f ? -1 : int(std::lround(std::min(ring, 1.f) * kRingSteps));
    static StampBook icons(1024);
    canvas.stamp(icons.of({ std::uint64_t(look.family), std::uint64_t(button), std::uint64_t(look.size), std::uint64_t(width), std::uint64_t(step + 1), std::uint64_t(lit) | std::uint64_t(tilt) << 1 },
                          [&] { return icon_art(shape, look.size, width, room, lit, float(step) / kRingSteps, tilt); }), left, top, kCover);
    if (shape.text.empty() || !look.font || !look.pal) return;
    if (tilt) left += room / 2;
    const auto& ink = lit ? kFill : kInk;
    const int text_top = top + (look.size - look.font->line_height()) / 2 - look.lift;
    look.font->draw_tinted(canvas, std::uint32_t(canvas.width()), std::uint32_t(fb_height()), *look.pal,
                           left + (width - look.font->measure(shape.text) + 1) / 2, text_top, shape.text, ink[0], ink[1], ink[2]);
}

int measure_prompt(const PromptLook& look, std::string_view prompt) {
    int width = 0;
    walk_prompt(prompt, [&](std::string_view text) { width += look.font ? look.font->measure(text) : 0; },
                [&](Button button, bool hold, bool tilt) { width += button_width(look, button, tilt) + (hold ? 2 * kRingRoom + (look.font ? look.font->measure(hold_word(look)) : 0) : 0); });
    return width;
}

int draw_prompt(const Canvas& canvas, const PromptLook& look, int left, int top, std::string_view prompt, const HoldRing& ring) {
    const auto words = [&](std::string_view text) {
        if (!look.font || !look.pal) return;
        left = look.font->draw_tinted(canvas, std::uint32_t(canvas.width()), std::uint32_t(fb_height()), *look.pal, left,
                                      top + (look.size - look.font->line_height()) / 2 - look.lift, text, look.tint[0], look.tint[1], look.tint[2]);
    };
    walk_prompt(prompt, words,
        [&](Button button, bool hold, bool tilt) {
            if (hold) words(hold_word(look));
            const bool going = hold && button == ring.button && ring.done > 0.f;
            draw_button(canvas, look, button, left + (hold ? kRingRoom : 0), top, going, !hold ? -1.f : going ? ring.done : 0.f, tilt);
            left += button_width(look, button, tilt) + (hold ? 2 * kRingRoom : 0);
        });
    return left;
}

}  // namespace d2d::client::pad
