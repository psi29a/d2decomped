// SPDX-License-Identifier: GPL-3.0-or-later
// The `fs` alias, apart from game.hpp: <filesystem> is dear to read.
#pragma once

#include <filesystem>   // IWYU pragma: keep (namespace fs)

namespace d2d::game {

namespace fs = std::filesystem;

}  // namespace d2d::game
