// SPDX-License-Identifier: GPL-3.0-or-later
// One thumb on a skill button: a tap, a drag that aims, or a flick toward the attack button for the second skill;
// and what the game asks once the flick is learned. docs/design/controller-touch.md "The flick".
#pragma once

#include "input/touch/layout.hpp"

#include <cstdint>
#include <utility>
#include <vector>

namespace d2d::client::touch {

// ponytail: the times and lengths are from drawings; nobody has played them.
inline constexpr std::uint32_t kFlickMs = 180;               // a flick, and a tap, is over by then
inline constexpr float kFlickLength = 4.f * kMillimetre;
inline constexpr float kFlickSpeed = 30.f * kMillimetre * .001f;   // a millisecond, lately: a slide is slower
inline constexpr float kFlickCone = .883f;                   // the cosine of 28 degrees, each side of the way to the attack button
inline constexpr float kTapLength = 2.5f * kMillimetre;
inline constexpr float kAimSlop = 10.f;
inline constexpr float kReturned = 1.7f * kMillimetre;       // this near where it began, a drag is taken back
inline constexpr float kLeash = 12.f * kMillimetre;           // a blow's: as far as its middle stays put
inline constexpr float kStroke = 4.f * kMillimetre;          // shorter than this from a rest, it's no swipe
inline constexpr std::uint32_t kRestMs = 130;
inline constexpr std::uint32_t kFlickSettleMs = 120;         // the thumb's run-out after a flick aims nothing

/** A thumb's way on a skill button, from its landing to its lift. */
class SkillDrag {
public:
    void begin(float x, float y, float attack_x, float attack_y, bool can_flick, std::uint32_t now);
    /** True on the one move that makes it a flick. */
    bool move(float x, float y, std::uint32_t now);
    /** The lift: a short one that barely moved is a tap again, aiming nothing. */
    bool lift(float x, float y, std::uint32_t now);
    /** Goes on from (x, y) as an aim: a slide from the II button leaving the arc. */
    void aim_from(float x, float y);
    /** A blow's aim, move by move: from its middle to the thumb, as a stick's; a straight swipe from a rest that ends nearer in or further out points its own way. */
    void point(float x, float y, std::uint32_t now);

    [[nodiscard]] bool flicked() const { return flicked_; }
    [[nodiscard]] bool dragged() const { return dragged_; }
    /** Brought back to where it began: a lift now casts nothing. */
    [[nodiscard]] bool returned() const { return returned_; }
    [[nodiscard]] float origin_x() const { return origin_x_; }
    [[nodiscard]] float origin_y() const { return origin_y_; }

private:
    float start_x_ = 0, start_y_ = 0, origin_x_ = 0, origin_y_ = 0;
    float toward_x_ = 0, toward_y_ = 0;                      // the way to the attack button, one long
    std::uint32_t started_ = 0, flicked_at_ = 0;
    struct Spot { float x = 0, y = 0; };
    [[nodiscard]] bool swipes(float x, float y) const;
    Spot middle_, rest_, still_;                             // the blow's: its middle, where the thumb last rested, and where it has been since `still_at_`
    std::uint32_t still_at_ = 0;
    std::vector<Spot> way_;                                  // since it rested, a millimetre apart
    bool points_ = false, swiping_ = false;
    struct Mark { float x = 0, y = 0; std::uint32_t when = 0; } before_, lately_, seen_;   // where it was, some 40 to 80 ms ago; the last one told
    bool can_flick_ = false, flicked_ = false, dragged_ = false, left_ = false, returned_ = false;
};

/** How the second skills are reached. */
enum class SecondSkills : std::uint8_t { Both, Flick, Button };

/** What the game asks about the II button, and when. */
class FlickLesson {
public:
    enum class Ask : std::uint8_t { None, RemoveButton, BringBack };

    SecondSkills way = SecondSkills::Both;
    int good = 0;                                            // flicks that cast, so far
    int refused = 0;                                         // "Not now", at most twice
    int undo_fights = 0;                                     // the Undo stays while above 0
    int missed = 0;                                          // since the button went, less the good ones
    bool offered_back = false;

    void cast() { unsaved_ = true; ++good; if (missed > 0) --missed; }
    void miss() { if (way == SecondSkills::Flick) { unsaved_ = true; ++missed; } }
    void fight_over() { if (undo_fights > 0) { unsaved_ = true; --undo_fights; } }
    /** True once after a change, and only when `calm`: a flick in a fight writes no file. */
    [[nodiscard]] bool saves_now(bool calm) { return calm && std::exchange(unsaved_, false); }
    /** The question to put now, `calm` with no enemy near. */
    [[nodiscard]] Ask ask(bool calm) const;
    void answer(Ask asked, bool yes);
    void undo() { way = SecondSkills::Both; undo_fights = 0; refused = 2; }
    /** The word "Flick" by the button until it has worked three times. */
    [[nodiscard]] bool shows_word() const { return way != SecondSkills::Button && good < 3; }

private:
    bool unsaved_ = false;
};

} // namespace d2d::client::touch
