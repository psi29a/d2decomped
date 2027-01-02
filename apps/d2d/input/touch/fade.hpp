// SPDX-License-Identifier: GPL-3.0-or-later
// How much of each touch control is seen: all of it when it's needed, a third when it isn't.
#pragma once

#include <array>
#include <cstddef>
#include <cstdint>

namespace d2d::client::touch {

/** The moment, as far as the controls' fading goes. */
struct Moment {
    bool town = false, enemy_near = false;
    float life = 1.f, mana = 1.f;                            // shares
    bool notice = false;                                     // points to spend, or a quest's news: under the Menu button
};

enum class Fading : std::uint8_t { Skills, Life, Mana, Stick, Menus, Count };

inline constexpr float kQuiet = .34f, kLowLife = .3f;

/** How much of a group is seen once it has rested, 0 to 1. */
[[nodiscard]] constexpr float rest_level(Fading group, const Moment& moment) {
    const bool low = moment.life < kLowLife;
    switch (group) {
        case Fading::Skills: return moment.enemy_near && !moment.town ? 1.f : kQuiet;
        case Fading::Life:   return moment.life < .5f || (moment.enemy_near && !moment.town) ? 1.f : kQuiet;
        case Fading::Mana:   return low ? .6f : (moment.enemy_near && !moment.town) || (!moment.town && moment.mana < .99f) ? 1.f : kQuiet;
        case Fading::Stick:  return moment.town ? kQuiet : 1.f;
        case Fading::Menus:  return low ? .15f : moment.town || moment.notice ? 1.f : kQuiet;
        case Fading::Count:  break;
    }
    return 1.f;
}

/** Each group's level now: up at once, down over a second after four quiet ones. */
class Fades {
public:
    // ponytail: guesses, nobody has played them.
    static constexpr std::uint32_t kRestMs = 4000, kFadeMs = 1000;

    void update(const Moment& moment, std::uint32_t now_ms);
    /** The group is in use: whole again. */
    void wake(Fading group, std::uint32_t now_ms) { states_[std::size_t(group)] = { 1.f, now_ms }; }
    [[nodiscard]] float level(Fading group) const { return states_[std::size_t(group)].level; }

private:
    struct State { float level = 1.f; std::uint32_t needed = 0; };
    std::array<State, std::size_t(Fading::Count)> states_{};
    std::uint32_t last_ = 0;
};

} // namespace d2d::client::touch
