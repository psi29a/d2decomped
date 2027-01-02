// SPDX-License-Identifier: GPL-3.0-or-later
// Where the touch controls are, in logical viewport coordinates. No SDL, game rules or saves.
#pragma once

#include <array>
#include <cmath>
#include <cstddef>
#include <optional>

namespace d2d::client::touch {

struct Box {
    float x, y, width, height;
    /** The left and top edges are in, the right and bottom ones out. */
    [[nodiscard]] bool contains(float point_x, float point_y) const { return point_x >= x && point_x < x + width && point_y >= y && point_y < y + height; }
    [[nodiscard]] bool shown() const { return width > 0.f; }
    [[nodiscard]] float centre_x() const { return x + width * .5f; }
    [[nodiscard]] float centre_y() const { return y + height * .5f; }
    bool operator==(const Box&) const = default;
};
[[nodiscard]] inline Box round_box(float centre_x, float centre_y, float radius) { return { centre_x - radius, centre_y - radius, 2 * radius, 2 * radius }; }

// Inset within the full-width logical viewport (main.cpp from SDL safe area).
struct SafeInset { float left = 0, top = 0, right = 0, bottom = 0; };
inline SafeInset safe_inset;
inline float viewport_width = 800.f;
// The UI's band in the viewport (main.cpp): the in-game screen's width and height (screen.hpp), 800 x 600
// or 640 x 480; a widescreen viewport is wider than the band, centred on it.
inline float band_width = 800.f, viewport_height = 600.f;
inline float legacy_offset() { return float((int(viewport_width) - int(band_width)) / 2); }
inline float to_legacy_x(float point_x) { return point_x - legacy_offset(); }
inline float to_viewport_x(float point_x) { return point_x + legacy_offset(); }
inline Box translate_legacy_box(Box box) { box.x = to_viewport_x(box.x); return box; }

/** A screen under this is laid out closer: 640 x 480. */
inline constexpr float kLowScreen = 560.f;
[[nodiscard]] inline float layout_scale() { return viewport_height < kLowScreen ? .8f : 1.f; }
/** One millimetre on a phone about 72 mm high, a Galaxy S24 Ultra held sideways: the gestures' lengths are in these. */
inline constexpr float kMillimetre = 8.3f;

/** Four skills in an arc round the large attack button, and up to four more that the player adds. */
inline constexpr int kArcSkills = 4, kExtraSkills = 4, kSkillButtons = kArcSkills + kExtraSkills, kAttackBind = kSkillButtons;

/** Every control with a feedback channel, by number: the skills first, by their slot. */
enum Button : int {
    kSkillFirst = 0, kAttackButton = kAttackBind, kLife, kMana, kChipBag, kChipSkills, kChipStats, kChipQuest, kChipBind,
    kMenu, kMap, kPage, kWeapon, kInteract, kRejuvenation, kNames, kChat, kButtonCount
};

/** What the fight's layout depends on; the session sets it before each event and each frame. */
struct LayoutState {
    bool second_button = true;        // the II button is there; without it the skills are larger
    bool weapon = false;              // the spare set holds something
    bool rejuvenation = false;        // the belt holds a rejuvenation potion
    bool interact = false;            // something is in reach
    unsigned extra = 0;               // the skill buttons the player has added: a bit each
    float hurt = 0.f;                 // the life globe's growth, 0 at half life to 1 at a fifth
    float drained = 0.f;              // the mana globe's, by the same measure
    struct Offset { float x = 0, y = 0; };
    std::array<Offset, kButtonCount> moved{};   // the player's own places, off the standard ones
    Offset stick_moved{};
    std::array<int, kButtonCount> sized{};      // the player's own sizes, in tenths off the standard one
};
/** The least and the most of LayoutState::sized. */
inline constexpr int kSmallest = -2, kLargest = 4;
inline LayoutState layout_state;

/** How far a globe has grown at this share of its pool: from half of it down to a fifth. */
[[nodiscard]] constexpr float hurt_growth(float life) { return life >= .5f ? 0.f : life <= .2f ? 1.f : (.5f - life) / .3f; }

/** A control that isn't there has an empty box. */
struct Layout {
    std::array<Box, kButtonCount> buttons{};
    Box move{}, move_visual{};        // where the stick may come up, and where it rests
    Box quest_track{};

    [[nodiscard]] const Box& operator[](int button) const { return buttons[std::size_t(button)]; }
    [[nodiscard]] const Box& skill(int slot) const { return buttons[std::size_t(kSkillFirst + slot)]; }
};

[[nodiscard]] Layout layout_boxes();
/** The signs for worn out gear and arrows running low, `width` by `height`: at the top beside the corner's buttons, clear of any that its player moved there. */
[[nodiscard]] Box warning_place(const Layout& layout, float width, float height);
/** What's in reach while a page covers the right half: by the stick, for the thumb that walks. */
[[nodiscard]] Box beside_use(const Layout& layout);
/** The belt's four columns round a held life or mana globe, on the screen whole. */
[[nodiscard]] std::array<Box, 4> belt_fan(const Box& globe);

/** How far past a button's rim a touch still means it. */
inline constexpr float kButtonReach = 10.f;
/** How far a point is past a round control's rim; inside it, below 0. */
[[nodiscard]] inline float past_rim(const Box& box, float x, float y) {
    return std::hypot(x - box.centre_x(), y - box.centre_y()) - box.width * .5f;
}
/** The fight's control nearest a touch, or -1. */
[[nodiscard]] int button_at(const Layout& layout, float x, float y);
/** The skill button nearest a touch, `kAttackBind` for the large one, or -1. */
[[nodiscard]] int bind_slot_at(const Layout& layout, float x, float y);
/** The panels' chips along the top left, there while one is open: the button, or -1. */
[[nodiscard]] int chip_at(const Layout& layout, float x, float y);
/** Whether a button, or the stick at rest for kButtonCount, stands on another. */
[[nodiscard]] bool crowded(const Layout& layout, int button);
/** The same with the globes as they are, small and grown whole: what's to be kept has room for both. */
[[nodiscard]] bool crowded_ever(int button);
/** Whether a button hides the hero. */
[[nodiscard]] bool over_hero(const Box& box);
/** Where Layout's own window stands. */
[[nodiscard]] Box arrange_place();
/** Whether a round control reaches under it. */
[[nodiscard]] bool under_arrange(const Box& box);
/** For a control its player moved to where that window hides it: its standard place, or the clear one nearest that. None if it's in sight, or no place is clear. */
[[nodiscard]] std::optional<LayoutState::Offset> out_from_under(int button);
/** Where each skill button not yet added would go: its own place, or the one nearest that is clear of all the others; none without room. */
using FreePlaces = std::array<std::optional<Box>, kExtraSkills>;
[[nodiscard]] FreePlaces free_places();
/** Whether a touch on the field is a control's and not the world's. */
[[nodiscard]] bool chrome_hit(float x, float y);

} // namespace d2d::client::touch
