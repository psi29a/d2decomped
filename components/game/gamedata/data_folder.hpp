// SPDX-License-Identifier: GPL-3.0-or-later
// The MPQs' folder (GameData::data_folder), apart from gamedata.hpp: <filesystem> is dear to read.
#pragma once

#include <filesystem>

namespace d2d::game {

struct DataFolder { std::filesystem::path path; };

}  // namespace d2d::game
