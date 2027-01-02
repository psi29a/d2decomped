// SPDX-License-Identifier: GPL-3.0-or-later
// The `fs` alias, apart from game.hpp: <filesystem> is dear to read.
// IWYU pragma: always_keep (an alias: clang-tidy sees no use of it)
#pragma once

#include <filesystem>   // IWYU pragma: keep (namespace fs)

namespace d2d::game {

namespace fs = std::filesystem;

}  // namespace d2d::game
