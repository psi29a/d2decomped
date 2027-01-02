// SPDX-License-Identifier: GPL-3.0-or-later
// The phone's own vibration (not a pad's rumble): short clicks for touches, and the shakes a pad would have.
#pragma once

#include "input/touch/feel.hpp"

#include <SDL3/SDL_haptic.h>

#include <cstdint>

namespace d2d::client::touch {

// Opens the device's motor at the first buzz, so a session without touch never does.
class Buzz {
public:
    Buzz() = default;
    ~Buzz();
    Buzz(const Buzz&) = delete;
    Buzz& operator=(const Buzz&) = delete;
    /** `setting` is Config::rumble's: 0 is off, 1 standard, 2 light, 3 strong. */
    void feel(Feel what, int setting);
    /** A pad's shake (pad::Shake), at the strength it would have there. */
    void shake(float strength, std::uint32_t length_ms);

private:
    void rumble(float strength, std::uint32_t length_ms);

    SDL_Haptic* motor_ = nullptr;
    bool tried_ = false;
};

} // namespace d2d::client::touch
