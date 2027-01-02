// SPDX-License-Identifier: GPL-3.0-or-later
// The phone's own keyboard: how much of the screen it's over.
#pragma once

namespace d2d::client::touch {

/** Pixels up from the screen's foot, 0 without one, or where the system doesn't say. */
[[nodiscard]] int keyboard_covers();

} // namespace d2d::client::touch
