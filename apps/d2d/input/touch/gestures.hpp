// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "input/gamepad_map.hpp"
#include "input/touch/input.hpp"

#include <cstdint>
#include <span>
#include <vector>

namespace d2d::client::touch {

inline constexpr std::uint32_t kHoldMs = 300;
// A held gesture activates only after a short tap has had time to finish.
struct HoldGesture {
    std::int64_t finger = -1;
    std::uint32_t started = 0;
    bool activated = false;

    void begin(std::int64_t owner, std::uint32_t now) { finger = owner; started = now; activated = false; }
    bool update(std::uint32_t now, std::uint32_t delay = kHoldMs);
    void clear() { finger = -1; activated = false; }
};

// Screen-space limits of the two-to-one drag projection.
inline constexpr float kSkillAimX = 370.f, kSkillAimUp = 250.f, kSkillAimDown = 210.f;

/** How long a drag stays on an enemy before its blows begin: a flick's over sooner. */
inline constexpr std::uint32_t kEngageMs = 150;

struct SkillHold : HoldGesture {
    int target = -1;
    float aim_x = 0, aim_y = 0;
    bool cancelled = false, chases = false, at_caster = false, sent = false;
    bool struck = false;                                     // it has cast at all: what a press is owed, the stick over or not
    bool walked = false;                                     // the stick has had the hero since: whoever is about will do, not only who's ahead
    int sent_to = -1;
    int engaged = -1;                                        // whom an aimed blow has rested on, since when
    std::uint32_t engaged_since = 0;
    int held_for = -1;                                       // whom an aimed blow is held on, and the thumb's way that points at them best
    float held_x = 0, held_y = 0;
    int felt = -1;                                           // whom the last tick of the phone was for
    std::uint32_t sent_at = 0;

    void begin(std::int64_t owner, std::uint32_t now, int unit, float direction_x, float direction_y, bool centered = false);
    void steer(float direction_x, float direction_y);
    /** The thumb is on the move: the hold starts over, until it has once begun. */
    void restart(std::uint32_t now) { if (!activated) started = now; }
    /** An aimed blow on `unit`: once it has stayed on the same one for a moment, the hold begins, whether the thumb rests or not. */
    void engage(std::uint32_t now, int unit);
    [[nodiscard]] bool release_casts() const { return !activated && !cancelled; }
    bool active(std::uint32_t now) { return !cancelled && update(now); }
    /** `foes`, the one a blow is held on standing no further off the thumb's way than twice what the thumb has turned: the hero's own walk doesn't let go of them. */
    [[nodiscard]] std::vector<pad::Candidate> as_aimed(float x, float y, std::span<const pad::Candidate> foes);
    void resolve(Target& preview, float x, float y, std::span<const pad::Candidate> foes, const pad::Aim& aim);
    bool dispatch(std::uint32_t now, bool ready, std::uint32_t interval);
    /** The stick clearly over while it's held: an undragged one follows the way walked, `x` and `y`, for whom to go on with. */
    void walk(float x, float y, bool aimed);
    void clear() { *this = {}; }
};

/** The death screen's Continue: a finger put down on it well after the screen came up, then lifted there. The fight's own thumbs don't count. */
struct DeathTap {
    static constexpr std::uint32_t kGuardMs = 1000;
    bool shown_last = false, held = false, inside = false;
    std::uint32_t since = 0;
    std::int64_t finger = -1;

    /** Once a frame; true as the screen comes up. */
    bool frame(bool shown, std::uint32_t now);
    [[nodiscard]] bool ready(std::uint32_t now) const { return shown_last && std::int32_t(now - since) >= std::int32_t(kGuardMs); }
    /** True for the lift that goes on. */
    bool event(std::int64_t owner, Phase phase, std::uint32_t now, bool on_button = true);
};

// A modal may consume another finger's release: discard all pending field gestures.
void cancel_modal_gestures(bool modal, Input& input, HoldGesture& pickup, SkillHold& skill, std::int64_t& ground_finger);

} // namespace d2d::client::touch
