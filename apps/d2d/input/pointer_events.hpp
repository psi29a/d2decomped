// SPDX-License-Identifier: GPL-3.0-or-later
// Where a frame's poll of SDL events ends (pointer_events.cpp).
#pragma once

#include "ui.hpp"

#include <cstdint>

namespace d2d::client {

// Whether an event of SDL type `next_type` waits for the next frame: a
// press or a release is in this frame's snapshot and the event would move
// the pointer or change a button, so every reader tests both where they were (#545).
[[nodiscard]] bool waits_for_next_frame(const Mouse& mouse, std::uint32_t next_type);

// Whether the OS pointer can show the hand. While pointer events wait for the next frame it's ahead of the
// frame's mouse, which says nothing about who moves the hand: it stays as it was.
[[nodiscard]] constexpr bool os_pointer_has_hand(bool pointer_events_wait, bool shown_last_frame, bool pointer_at_hand) {
    return pointer_events_wait ? shown_last_frame : pointer_at_hand;
}

}  // namespace d2d::client
