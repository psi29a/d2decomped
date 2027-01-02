// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/fade.hpp"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <utility>

namespace d2d::client::touch {

void Fades::update(const Moment& moment, std::uint32_t now_ms) {
    const float step = float(std::min(now_ms - std::exchange(last_, now_ms), kFadeMs)) / float(kFadeMs);
    for (std::size_t group = 0; group < states_.size(); ++group) {
        auto& state = states_[group];
        const float rest = rest_level(Fading(group), moment);
        if (rest >= state.level) {
            state.level = rest;
            if (rest >= 1.f) state.needed = now_ms;
        } else if (now_ms - state.needed >= kRestMs) state.level = std::max(rest, state.level - step);
    }
}

} // namespace d2d::client::touch
