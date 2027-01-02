// SPDX-License-Identifier: GPL-3.0-or-later
// std::format of a Fine, apart from units.hpp: <format> is dear to read.
// IWYU pragma: always_keep (a formatter: clang-tidy sees no use of it)
#pragma once

#include "units.hpp"

#include <format>

// A Fine prints as its cells (the logs, devctl). Any context: libc++ 18
// (the Android NDK's) tests formattable with one that isn't format_context.
template <>
struct std::formatter<d2d::game::Fine> : std::formatter<float> {
    auto format(d2d::game::Fine fine, auto& context) const { return std::formatter<float>::format(float(fine), context); }
};
