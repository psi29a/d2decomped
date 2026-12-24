// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "input/gamepad_map.hpp"
#include "input/pad_glyph.hpp"

#include <string>

namespace d2d::client {

/**
 * Describe Identify confirmation using only configured controller inputs, as icons. Missing
 * bindings and duplicate buttons are omitted; an invalid target retains the selection instruction.
 */
[[nodiscard]] inline std::string identify_prompt(const pad::Bindings& bindings, bool valid) {
    const auto icon_of = [&](pad::Action action) {
        const auto button = pad::button_of(bindings, action);
        return button == pad::Bindings::kNone ? std::string{} : pad::glyph(button);
    };
    std::string prompt = "Choose an unidentified item";
    if (valid) {
        auto inputs = icon_of(pad::Action::Primary);
        const auto interact = icon_of(pad::Action::Interact);
        if (!interact.empty() && interact != inputs) inputs += (inputs.empty() ? "" : " / ") + interact;
        prompt = inputs + (inputs.empty() ? "" : " ") + "Identify item";
    }
    if (const auto cancel = icon_of(pad::Action::Back); !cancel.empty()) prompt += "    " + cancel + " Cancel";
    return prompt;
}

} // namespace d2d::client
