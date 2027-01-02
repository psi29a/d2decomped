// SPDX-License-Identifier: GPL-3.0-or-later
// The touch controls' drawing: stone rings with a gold line, globes, icons, plates and words, any of it part faded.
#pragma once

#include "common.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/sign.hpp"
#include "input/touch/theme.hpp"
#include "render/canvas.hpp"
#include "render/draw_list.hpp"

#include <d2s_items.hpp>
#include <dc6.hpp>
#include <font.hpp>
#include <palette.hpp>

#include <array>
#include <cstdint>
#include <string>
#include <string_view>

namespace d2d::client {

struct Scene;

using TouchColour = std::array<int, 3>;
namespace touch_colours {
inline constexpr TouchColour kGold{ 217, 184, 103 }, kDimGold{ 142, 106, 44 }, kLightGold{ 233, 207, 138 };
inline constexpr TouchColour kEdgeGold{ 176, 138, 70 }, kEdgeOff{ 96, 76, 40 }, kAim{ 236, 204, 128 };   // a round button at rest, and one that does nothing now; the aim line
inline constexpr TouchColour kStoneGold{ 196, 152, 74 }, kOnGold{ 36, 24, 10 };   // a filled button, and its sign
inline constexpr TouchColour kSecond{ 255, 215, 122 }, kFirst{ 143, 220, 255 }, kFirstRest{ 191, 227, 255 };
inline constexpr TouchColour kFoe{ 255, 59, 46 }, kPurple{ 199, 125, 255 }, kCure{ 140, 224, 122 }, kGrey{ 169, 161, 150 };
inline constexpr TouchColour kDark{ 6, 5, 5 }, kWords{ 199, 179, 119 };
// The stone panel's: letters lit and plain, a quieter title, a value from before, less than before, a well's edge.
inline constexpr TouchColour kLit{ 255, 214, 96 }, kPlain{ 255, 255, 255 }, kTitle{ 216, 190, 122 }, kOld{ 150, 146, 140 }, kLess{ 255, 77, 77 };   // the last, the game's red
inline constexpr TouchColour kEdge{ 216, 190, 122 }, kEdgeShade{ 140, 112, 62 }, kGlow{ 255, 214, 122 }, kDead{ 176, 170, 160 };   // the last, words on what does nothing now
}  // namespace touch_colours

/** 12450 as 12,450. */
[[nodiscard]] std::string with_commas(std::int64_t number);

/** The one frame's painter; what it makes for good is kept between frames. */
class TouchPainter {
public:
    /** `palette`: none, the act's. */
    TouchPainter(const Canvas& canvas, const Scene& scene, const d2d::palette::Palette* palette = nullptr);

    /** How much of what follows is seen, 0 to 1. */
    float level = 1.f;
    /** And of all but what a held globe is about: times `level`. */
    float dim = 1.f;
    /** Words in the game's own colours, which its brightness lifts, and not as light as they're given. */
    bool lifted = false;
    /** How much larger than the game's own letters a button's words may be, where it has room. */
    float letters = 1.f;

    void disc(float centre_x, float centre_y, float radius, const TouchColour& colour, float seen = 1.f) const;
    void ring(float centre_x, float centre_y, float radius, const TouchColour& colour, float seen = 1.f) const;
    void press(const touch::Box& box) const;
    /**
     * A round button: `draw` fills what its edge leaves free, and the edge goes over the picture's own. Stone with a bronze
     * lip, the same for all; kEdgeGold is a button at rest, kEdgeOff one that does nothing now, any other colour lights it.
     */
    template <class Draw>
    void round_button(const touch::Box& box, const TouchColour& state, Draw draw) const {
        button_ground(box, state);
        draw(inside_edge(box));
        button_rim(box, state);
    }
    /** The glow a lit one has, by itself: round one that's drawn already. */
    void button_glow(const touch::Box& box, const TouchColour& state, float seen) const;
    /** A plain ring of the same stone. */
    void stone_ring(float centre_x, float centre_y, float radius) const;
    /** Worn iron, lighter in its middle: for an item in a round button. */
    void ground_disc(const touch::Box& box) const;
    /** The stick's parts: the ring that's the stamina left, the runner on top of it, and its knob. */
    enum class Sprint : std::uint8_t { Walks, Runs, RunsLow, Spent };
    /** What's gained of the way to the next level, round a button. */
    void gauge_ring(const touch::Box& box, float share) const;
    void stamina_ring(float centre_x, float centre_y, float radius, float share, const TouchColour& colour, Sprint sprint) const;
    void runner(float centre_x, float centre_y, float radius, Sprint sprint) const;
    void stick_knob(float centre_x, float centre_y, float radius) const;
    /** The arrowhead on the second skill's edge, on the way (toward_x, toward_y) to flick. */
    void pointer(float centre_x, float centre_y, float radius, float toward_x, float toward_y, const TouchColour& colour) const;
    /** What the edge leaves free for its picture. */
    [[nodiscard]] static touch::Box inside_edge(const touch::Box& box);

    /** How a picture is shown: as the game has it; a skill's, its white worked as silver; pressed; or dark red, as it can't be used. */
    enum class Finish : std::uint8_t { Game, Silver, Pressed, Off };
    void skill(const touch::Box& box, int skill_id, Finish finish = Finish::Silver) const;
    void skill_square(const touch::Box& box, int skill_id) const;
    void skill_at(int skill_id, int left, int top) const;
    /** An action's picture as the controller's buttons have it (draw_action_icon), filling a round button; `lit` 0 to 4. */
    void action(const touch::Box& box, int action, int lit = 4) const;
    /** What the game has no art for: a sign on the same stone. */
    void action(const touch::Box& box, touch::Sign sign, int lit = 4) const;
    void action_filled(const touch::Box& box, touch::Sign sign) const;
    /** Either's figure alone, for a square button's own stone. */
    void figure(const touch::Box& box, touch::Sign sign, int lit) const;
    /** A skill's button with none on it, and one with it, away from the fight's own (touch_list_draw.cpp). */
    void empty_place(const touch::Box& box, const TouchColour& colour) const;
    void placed_skill(const touch::Box& box, int id) const;
    /** The part of a square picture between two edges: a skill's or an action's. */
    void square_part(const touch::Box& box, int id, float left, float right) const;
    [[nodiscard]] bool has_skill_icon(int skill_id) const;
    /** `bright`: lit up, for a dark picture in a small ring. */
    void item(const touch::Box& box, const d2d::d2s::Item& item, float margin, bool larger = false, bool bright = false) const;
    [[nodiscard]] const d2d::font::Font& largest(std::string_view text, float width, float height) const;
    void item_in_round(const touch::Box& box, const d2d::d2s::Item& item, bool bright = false) const;
    [[nodiscard]] static TouchColour legible(const std::array<std::uint8_t, 3>& rgb);
    /** A frame at `scale` in the middle of `box`. */
    void sprite(const d2d::dc6::Frame& frame, const d2d::palette::Palette& pal, const touch::Box& box, float scale, bool bright = false) const;
    /** A globe filled to its share, `purple` for a rejuvenation potion's. */
    enum class Globe { Life, Poisoned, Mana, Purple };
    void globe(const touch::Box& box, Globe kind, std::int64_t now, std::int64_t most, int preview_rows) const;

    /** A dark plate with a gold line, for words or a value. */
    void plate(const touch::Box& box, const TouchColour& line = touch_colours::kDimGold, float seen = .82f) const;
    void fill(const touch::Box& box, const TouchColour& colour, float seen = 1.f) const;
    void outline(const touch::Box& box, const TouchColour& colour, int thick, float seen = 1.f) const;
    /** The second skills' sign, II, or I. */
    void numeral(const touch::Box& box, bool two, const TouchColour& colour) const;
    int words(const d2d::font::Font& font, float x, float y, std::string_view text, const TouchColour& colour = touch_colours::kWords) const;
    void words_centred(const d2d::font::Font& font, float centre_x, float y, std::string_view text, const TouchColour& colour = touch_colours::kWords) const;
    /** A heading in the middle of `box`, or from its left: the largest of the game's letters, and up to `larger` times those. */
    void heading(const touch::Box& box, std::string_view text, const TouchColour& colour, float larger, bool from_left = false) const;
    void words_larger(const d2d::font::Font& font, float centre_x, float y, std::string_view text, const TouchColour& colour, float scale) const;
    /** One line no wider than `width`: in `font`, or the smaller letters, those narrowed where even they're too wide. */
    void words_within(const d2d::font::Font& font, float width, float centre_x, float middle_y, std::string_view text, const TouchColour& colour) const;
    /** The red mark for points to spend, or news with none, round (centre_x, centre_y). */
    void points(float centre_x, float centre_y, float radius, std::int64_t count) const;
    /** A round count at a globe's lower right, or its upper. */
    void badge(const touch::Box& globe, std::string_view text, const TouchColour& colour = touch_colours::kPlain, bool above = false) const;
    /** A button's that does more when it's held: broken marks round it, `share` of them filled with gold from the top. */
    void hold_ring(const touch::Box& box, float share) const;
    void hold_frame(const touch::Box& box, float share) const;   // the same round squares
    /** A line of dots, whole or dashed. */
    void line(float from_x, float from_y, float to_x, float to_y, const TouchColour& colour, bool dashed, float seen = 1.f) const;

    /** The game's own art, `from` it (frame pixels) over `box`, averaged as it shrinks and blended as it grows. */
    struct Cut {
        touch::Box from{};                                   // none: the whole frame
        float end = 0.f;                                     // this much of each side keeps its shape, the middle gives
        bool mirror_x = false, mirror_y = false;
        float light = 1.f;
        bool round = false;                                  // only what's in the circle that `box` is round
        const d2d::palette::Palette* pal = nullptr;          // none: the act's
        Finish finish = Finish::Game;
    };
    void art(const touch::Box& box, const d2d::dc6::Frame& frame, const Cut& cut) const;
    void art(const touch::Box& box, const d2d::dc6::Sprite& sprite, std::uint32_t frame, const Cut& cut) const;   // nothing without the frame
    void art(const touch::Box& box, const d2d::dc6::Sprite& sprite, std::uint32_t frame) const;

    /** The half-screen panel: marble in a carved border. */
    void panel(const touch::Box& box) const;
    /** What's pressed: the game's carved stone, its corners the same on any size. */
    enum class Stone : std::uint8_t { Lit, Plain, Dead, Warns, Chosen };   // the one meant, any other, one that does nothing now, one to think about, one that's on
    /** `like`: the longest word of a row of them, so that they share its letters. */
    void stone_button(const touch::Box& box, std::string_view words, Stone kind, bool pressed, std::string_view like = {}) const;
    /** One with a figure over its words, as the menus' tabs and entries are; `beside`: at their left. */
    struct Face { std::string_view words{}; touch::Sign sign = touch::Sign::None; bool beside = false; };
    void icon_button(const touch::Box& box, const Face& face, Stone kind, bool pressed) const;
    void plus_button(const touch::Box& box, bool live, bool pressed) const;
    void minus_button(const touch::Box& box, bool live, bool pressed) const;
    /** Gold's plus or minus: a light sign on plain stone. */
    void sign_button(const touch::Box& box, bool plus, bool pressed) const;
    /** A black box with a thin gold edge, light above and dark below. */
    void well(const touch::Box& box, float seen = .95f) const;
    /** A well for an item: lighter in its middle, so a dark picture stands out. */
    void ground(const touch::Box& box, bool edge = true) const;
    void well_edge(const touch::Box& box) const;
    /** The brown frame with the bright edge: what's worn, what's chosen. */
    void bright_frame(const touch::Box& box, const TouchColour& inside, float seen = 1.f) const;
    /** A gold frame round what's picked, with a glow outside it. */
    void glow_frame(const touch::Box& box) const;
    /** One of the game's windows over the rest: the panel's marble and carving, smaller. */
    void window(const touch::Box& box) const { panel(box); }
    /** A gold arrow from an old value to a new one. */
    void arrow(float x, float centre_y, float length) const;

    [[nodiscard]] const d2d::palette::Palette& palette() const { return *palette_; }

private:
    void carved(const touch::Box& box, Stone kind, bool pressed) const;
    void begin_art(bool ramped);                                      // a frame's start: what was cut for another palette goes
    /** What letters are tinted by to be seen in `colour`, once the display's ramp has gone over them. Red is left to it: as written it's too dark to read. */
    [[nodiscard]] static TouchColour tint_of(const TouchColour& colour);
    [[nodiscard]] const d2d::palette::Palette& ink_of(const d2d::font::Font& font) const;
    void button_ground(const touch::Box& box, const TouchColour& state) const;
    void button_rim(const touch::Box& box, const TouchColour& state) const;
    /** One of the round art's stamps, made once round (0, 0) and laid round (x, y). */
    template <class DrawArt>
    void lay_round(const std::array<std::uint64_t, 4>& kind, float x, float y, float reach, DrawArt draw) const;
    [[nodiscard]] Share seen_at(float seen) const;               // `seen` of what's drawn, further by `level`

    const Canvas* canvas_;
    const Scene* scene_;
    const d2d::palette::Palette* palette_;
    std::uint64_t palette_number_ = 0;
};

}  // namespace d2d::client
